import csv
import hashlib
import io
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import func, select

from backend import db, ingestion, ml
from backend.repository import ensure, get, list_rows, scoped, update
from backend.security import Principal, authenticate

router = APIRouter(prefix="/api/v1")
Actor = Annotated[Principal, Depends(authenticate)]
Key = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]
Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def transaction(request):
    if request.app.state.engine is None:
        raise HTTPException(503, "Database unavailable")
    return request.app.state.engine.begin()


def require_model():
    if ml.model is None:
        raise HTTPException(503, "Prediction model unavailable")


def register(connection, actor):
    ensure(connection, db.tenants, ["id"], id=actor.tenant)
    ensure(connection, db.users, ["id"], id=actor.user)
    ensure(connection, db.memberships, ["tenant_id", "user_id"],
           tenant_id=actor.tenant, user_id=actor.user, role=actor.role)


def enqueue(connection, tenant, kind, target, key, payload):
    job = ensure(connection, db.jobs, ["tenant_id", "kind", "target", "key"],
                 tenant_id=tenant, kind=kind, target=target, key=key, payload=payload)
    if job["payload"] != payload:
        raise HTTPException(409, "Idempotency key already used with different input")
    return job


def preview(dataset, headers, rows, mapping):
    result = {"id": dataset["id"], "filename": dataset["filename"], "revision": dataset["revision"],
              "headers": headers, "mapping": mapping, "rows": len(rows), "status": "mapping_required"}
    if set(mapping) == set(ingestion.COLUMNS):
        valid, errors = ingestion.validate(headers, rows, mapping)
        result.update(status="validated", valid=len(valid), invalid=len(errors), errors=errors[:100],
                      preview=[{"row": n, "customerID": key, "attributes": data} for n, key, data in valid[:5]])
    return result


@router.get("/model/info")
def model_info(actor: Actor):
    require_model()
    return {"model": "XGBoost", "version": ml.version, "threshold": ml.threshold,
            "features": ml.features, "categories": ml.categories, "classes": {"0": "stay", "1": "churn"}}


@router.post("/datasets/upload", status_code=201)
def upload_dataset(request: Request, file: UploadFile, actor: Actor):
    actor.require("operator", "admin")
    require_model()
    filename, content = ingestion.upload(file)
    headers, rows = ingestion.read(filename, content)
    mapping = {name: name for name in ingestion.COLUMNS if name in headers}
    checksum = hashlib.sha256(filename.lower().rsplit(".", 1)[-1].encode() + b":" + content).hexdigest()
    with transaction(request) as connection:
        register(connection, actor)
        dataset = ensure(connection, db.datasets, ["tenant_id", "checksum"],
                         tenant_id=actor.tenant, checksum=checksum, filename=filename,
                         content=content, owner=actor.user, mapping=mapping)
        return preview(dataset, headers, rows, dataset["mapping"])


@router.post("/datasets/{id}/map")
def map_dataset(request: Request, id: str, mapping: dict[str, str], actor: Actor):
    actor.require("operator", "admin")
    require_model()
    with transaction(request) as connection:
        dataset = get(connection, db.datasets, actor.tenant, id, lock=True)
        headers, rows = ingestion.read(dataset["filename"], dataset["content"])
        ingestion.validate(headers, rows, mapping)
        if mapping != dataset["mapping"]:
            dataset.update(mapping=mapping, revision=dataset["revision"] + 1)
            update(connection, db.datasets, actor.tenant, id, mapping=mapping, revision=dataset["revision"])
        return preview(dataset, headers, rows, mapping)


@router.post("/datasets/{id}/score", status_code=202)
def score_dataset(request: Request, id: str, actor: Actor, key: Key):
    actor.require("operator", "admin")
    require_model()
    with transaction(request) as connection:
        dataset = get(connection, db.datasets, actor.tenant, id)
        if set(dataset["mapping"]) != set(ingestion.COLUMNS):
            raise HTTPException(422, "Complete column mapping first")
        return enqueue(connection, actor.tenant, "score", id, key, {
            "mapping": dataset["mapping"], "revision": dataset["revision"], "model_version": ml.version,
        })


@router.get("/jobs/{id}")
def job_status(request: Request, id: str, actor: Actor):
    with transaction(request) as connection:
        job = get(connection, db.jobs, actor.tenant, id)
    worker = request.app.state.worker
    if job["status"] == "queued" and worker:
        progress = worker.progress.get(id)
        if progress is not None:
            job.update(status="running", progress=progress)
    return job


@router.get("/jobs/{id}/predictions")
def export_predictions(request: Request, id: str, actor: Actor, limit: Limit = 100, offset: Offset = 0,
                       format: Literal["json", "csv"] = "json"):
    with transaction(request) as connection:
        get(connection, db.jobs, actor.tenant, id)
        query = select(db.predictions, db.snapshots.c.row_number, db.customers.c.external_id).join(
            db.snapshots, db.predictions.c.snapshot_id == db.snapshots.c.id
        ).join(db.customers, db.snapshots.c.customer_id == db.customers.c.id).where(
            scoped(db.snapshots, actor.tenant, job_id=id)
        ).order_by(db.snapshots.c.row_number).limit(limit).offset(offset)
        rows = [dict(row) for row in connection.execute(query).mappings()]
    if format == "json":
        return rows
    output = io.StringIO()
    columns = ["row_number", "external_id", "customer_id", "probability", "prediction",
               "threshold", "model_version", "created_at"]
    writer = csv.DictWriter(output, fieldnames=columns, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        if row["external_id"].startswith(("=", "+", "-", "@")):
            row["external_id"] = "'" + row["external_id"]
        writer.writerow(row)
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="predictions.csv"'})


def latest_predictions(tenant):
    table = db.predictions
    ranked = select(
        *table.c,
        func.row_number().over(partition_by=table.c.customer_id,
                               order_by=(table.c.created_at.desc(), table.c.id.desc())).label("rank"),
    ).where(scoped(table, tenant)).subquery()
    return select(ranked).where(ranked.c.rank == 1).subquery()


@router.get("/customers")
def customers(request: Request, actor: Actor, prediction: Literal["churn", "stay"] | None = None,
              sort: Literal["risk", "-risk"] = "-risk", limit: Limit = 100, offset: Offset = 0):
    latest = latest_predictions(actor.tenant)
    query = select(latest, db.customers.c.external_id).join(db.customers, latest.c.customer_id == db.customers.c.id)
    if prediction:
        query = query.where(latest.c.prediction == int(prediction == "churn"))
    order = latest.c.probability.desc() if sort == "-risk" else latest.c.probability.asc()
    with transaction(request) as connection:
        return [dict(row) for row in connection.execute(
            query.order_by(order, latest.c.customer_id).limit(limit).offset(offset)
        ).mappings()]


@router.get("/customers/{id}/predictions")
def customer_predictions(request: Request, id: str, actor: Actor, limit: Limit = 100, offset: Offset = 0):
    with transaction(request) as connection:
        get(connection, db.customers, actor.tenant, id)
        return list_rows(connection, db.predictions, actor.tenant, customer_id=id, limit=limit, offset=offset)


@router.get("/customers/{id}")
def customer_detail(request: Request, id: str, actor: Actor):
    with transaction(request) as connection:
        customer = get(connection, db.customers, actor.tenant, id)
        recent = list_rows(connection, db.predictions, actor.tenant, customer_id=id, limit=1)
        runs = list_rows(connection, db.investigations, actor.tenant, customer_id=id, limit=20)
        history = select(db.plans.c.id, db.actions.c.id.label("action_id"), db.actions.c.status).join(
            db.investigations, db.plans.c.investigation_id == db.investigations.c.id
        ).outerjoin(db.actions, db.actions.c.plan_id == db.plans.c.id).where(
            scoped(db.investigations, actor.tenant, customer_id=id)
        ).order_by(db.plans.c.created_at.desc()).limit(100)
        count = select(func.count()).select_from(db.evidence).where(scoped(db.evidence, actor.tenant, customer_id=id))
        return {**customer, "latest_prediction": recent[0] if recent else None,
                "profile": get(connection, db.snapshots, actor.tenant, recent[0]["snapshot_id"]) if recent else None,
                "evidence_count": connection.scalar(count), "investigations": [run["id"] for run in runs],
                "plan_actions": [dict(row) for row in connection.execute(history).mappings()]}
