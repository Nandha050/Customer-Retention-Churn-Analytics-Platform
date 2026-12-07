import logging
import os
from threading import Event, Thread

from sqlalchemy import select

from backend import db, ingestion, ml
from backend.repository import ensure, get, update

logger = logging.getLogger(__name__)
BATCH_SIZE = 256
MAX_ATTEMPTS = 3


def score(connection, job, report_progress):
    tenant = job["tenant_id"]
    dataset = get(connection, db.datasets, tenant, job["target"])
    headers, rows = ingestion.read(dataset["filename"], dataset["content"])
    valid, errors = ingestion.validate(headers, rows, job["payload"]["mapping"])
    if ml.version != job["payload"]["model_version"]:
        raise RuntimeError("Scoring model changed")
    report_progress(total=len(rows), processed=len(errors), invalid=len(errors), scored=0)
    for start in range(0, len(valid), BATCH_SIZE):
        chunk = valid[start:start + BATCH_SIZE]
        for (number, external_id, attributes), probability in zip(
            chunk, ml.probabilities([record[2] for record in chunk]), strict=True
        ):
            customer = ensure(connection, db.customers, ["tenant_id", "external_id"],
                              tenant_id=tenant, external_id=external_id)
            snapshot = db.insert(connection, db.snapshots, tenant_id=tenant, customer_id=customer["id"],
                                 dataset_id=dataset["id"], job_id=job["id"], row_number=number, attributes=attributes)
            db.insert(connection, db.predictions, tenant_id=tenant, customer_id=customer["id"],
                      snapshot_id=snapshot["id"], probability=float(probability),
                      prediction=int(probability >= ml.threshold), threshold=ml.threshold, model_version=ml.version)
        scored = start + len(chunk)
        report_progress(total=len(rows), processed=scored + len(errors), invalid=len(errors), scored=scored)
    return {"total": len(rows), "scored": len(valid), "invalid": len(errors), "errors": errors}


def claim_and_process(engine, report_progress):
    with engine.begin() as connection:
        query = select(db.jobs).where(db.jobs.c.status == "queued").order_by(
            db.jobs.c.created_at
        ).limit(1).with_for_update(skip_locked=True)
        job = connection.execute(query).mappings().first()
        if job is None:
            return False
        report_progress(job["id"])
        attempts = job["attempts"] + 1
        try:
            with connection.begin_nested():
                if job["kind"] == "score":
                    def scoring_progress(**counts):
                        report_progress(job["id"], **counts)

                    result = score(connection, job, scoring_progress)
                else:
                    from backend.investigation import investigate
                    result = investigate(connection, job)
            status = "completed"
            if result.get("invalid"):
                status = "partial_completed" if result["scored"] else "validation_failed"
        except Exception as exc:
            status = "failed" if attempts == MAX_ATTEMPTS else "queued"
            result = {"error": "Processing failed", "retrying": status == "queued"}
            logger.error("Job %s attempt %d failed (%s)", job["id"], attempts, type(exc).__name__)
        update(connection, db.jobs, job["tenant_id"], job["id"], status=status, attempts=attempts, result=result)
        return True


def process_one(engine, progress=None):
    job_id = None

    def report_progress(id, **counts):
        nonlocal job_id
        job_id = id
        if progress is not None:
            progress[id] = counts

    try:
        return claim_and_process(engine, report_progress)
    finally:
        if progress is not None and job_id is not None:
            progress.pop(job_id, None)


class Worker:
    def __init__(self, engine):
        self.stopped = Event()
        self.progress = {}
        self.thread = Thread(target=self.run, args=(engine,), daemon=True)

    def run(self, engine):
        while not self.stopped.is_set():
            try:
                if process_one(engine, self.progress):
                    continue
            except Exception as exc:
                logger.error("Queue unavailable (%s)", type(exc).__name__)
            self.stopped.wait(1)

    def start(self):
        if os.getenv("CHURN_DISABLE_WORKER") != "1":
            self.thread.start()

    def stop(self):
        self.stopped.set()
        if self.thread.is_alive():
            self.thread.join(timeout=5)
