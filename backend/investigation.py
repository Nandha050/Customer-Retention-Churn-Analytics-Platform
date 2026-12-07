import os
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import uuid4

import httpx
from fastapi import HTTPException, Request, UploadFile
from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select

from backend import db, ingestion, ml
from backend.api import Actor, Key, enqueue, require_model, router, transaction
from backend.repository import ensure, get, list_rows, scoped

Source = Literal["support", "billing", "usage", "feedback"]
SOURCE_CATEGORIES = {
    "support": {"unresolved_ticket", "repeat_issue"},
    "billing": {"disputed_charge", "payment_failure"},
    "usage": {"usage_decline", "onboarding_incomplete"},
    "feedback": {"price_concern", "service_concern"},
}


class EvidenceInput(BaseModel):
    customerID: str = Field(min_length=1, max_length=128)
    source: Source
    source_id: str = Field(min_length=1, max_length=128)
    occurred_at: datetime
    category: str
    description: str = Field(min_length=1, max_length=2000)

    @field_validator("occurred_at")
    @classmethod
    def timestamp(cls, value):
        if not value.tzinfo or value > datetime.now(timezone.utc):
            raise ValueError("Expected non-future timestamp with timezone")
        return value.astimezone(timezone.utc)


class Selection(BaseModel):
    prediction_id: str | None = None
    sources: list[Source] = Field(default_factory=lambda: list(SOURCE_CATEGORIES), max_length=4)


class BulkSelection(BaseModel):
    customer_ids: list[Annotated[str, Field(min_length=1, max_length=64)]] = Field(min_length=1, max_length=20)
    sources: list[Source] = Field(default_factory=lambda: list(SOURCE_CATEGORIES), max_length=4)


class Hypothesis(BaseModel):
    status: Literal["supported_hypothesis", "insufficient_evidence", "customer_confirmed"]
    source: Source | None = None
    category: str | None = None
    rationale: str
    evidence_ids: list[str]


class Ranking(BaseModel):
    evidence_ids: list[str] = Field(max_length=50)


def prioritize(records):
    # Only pass validated category metadata and temporary references to the provider.
    mode = os.getenv("CHURN_LLM_PROVIDER", "deterministic")
    config = (os.getenv("CHURN_LLM_URL"), os.getenv("CHURN_LLM_TOKEN"), os.getenv("CHURN_LLM_MODEL"))
    if mode != "http" or not all(config) or not records:
        return records, "deterministic-v1"
    url, token, model = config
    aliases = {str(index): record for index, record in enumerate(records)}
    options = [{"id": key, "source": row["source"], "category": row["category"]} for key, row in aliases.items()]
    try:
        response = httpx.post(
            url, headers={"Authorization": f"Bearer {token}"}, timeout=3,
            json={"model": model, "instruction": "Return every evidence ID once in review priority order.",
                  "options": options, "output_schema": Ranking.model_json_schema()},
        )
        response.raise_for_status()
        ranking = Ranking.model_validate(response.json()).evidence_ids
        if len(ranking) != len(aliases) or set(ranking) != set(aliases):
            raise ValueError("Invalid evidence ranking")
        return [aliases[key] for key in ranking], model
    except (httpx.HTTPError, ValueError):
        return records, "deterministic-v1"


@router.post("/evidence/upload", status_code=201)
def upload_evidence(request: Request, file: UploadFile, actor: Actor):
    actor.require("operator", "admin")
    filename, content = ingestion.upload(file)
    _, rows = ingestion.read(filename, content)
    errors, ids = [], []
    with transaction(request) as connection:
        for number, row, malformed in rows:
            try:
                entry = EvidenceInput.model_validate(row)
                if malformed or entry.category not in SOURCE_CATEGORIES[entry.source]:
                    raise ValueError
            except (ValidationError, ValueError):
                errors.append({"row": number, "reason": "Invalid evidence fields, category or row format"})
                continue
            customer_id = connection.scalar(select(db.customers.c.id).where(
                scoped(db.customers, actor.tenant, external_id=entry.customerID)
            ))
            if customer_id is None:
                errors.append({"row": number, "reason": "Unknown customerID"})
                continue
            data = entry.model_dump(exclude={"customerID", "occurred_at"})
            stored = ensure(connection, db.evidence, ["tenant_id", "customer_id", "source", "source_id"],
                            tenant_id=actor.tenant, customer_id=customer_id, **data,
                            occurred_at=entry.occurred_at.isoformat(timespec="microseconds"), provenance=filename)
            if any(stored[key] != value for key, value in data.items()) or stored["occurred_at"] != entry.occurred_at.isoformat(timespec="microseconds"):
                errors.append({"row": number, "reason": "Source ID already exists with different evidence"})
                continue
            ids.append(stored["id"])
    return {"evidence_ids": ids, "errors": errors}


def enqueue_investigation(connection, actor, customer, key, selection):
    get(connection, db.customers, actor.tenant, customer)
    prior = list_rows(connection, db.jobs, actor.tenant, kind="investigate", target=customer, key=key, limit=1)
    prediction_id = selection.prediction_id
    if prediction_id is None and prior:
        prediction_id = prior[0]["payload"]["prediction_id"]
    if prediction_id is None:
        rows = list_rows(connection, db.predictions, actor.tenant, customer_id=customer, limit=1)
        if not rows:
            raise HTTPException(409, "Customer has no prediction")
        prediction_id = rows[0]["id"]
    prediction = get(connection, db.predictions, actor.tenant, prediction_id)
    if prediction["customer_id"] != customer:
        raise HTTPException(404, "Record not found")
    if prediction["model_version"] != ml.version:
        raise HTTPException(409, "Matching model version unavailable")
    return enqueue(connection, actor.tenant, "investigate", customer, key, {
        "prediction_id": prediction_id, "sources": sorted(set(selection.sources)),
    })


@router.post("/customers/{id}/investigations", status_code=202)
def start_investigation(request: Request, id: str, actor: Actor, key: Key, selection: Selection | None = None):
    actor.require("operator", "admin")
    require_model()
    with transaction(request) as connection:
        return enqueue_investigation(connection, actor, id, key, selection or Selection())


@router.post("/investigations/bulk", status_code=202)
def start_bulk(request: Request, actor: Actor, key: Key, selection: BulkSelection):
    actor.require("operator", "admin")
    require_model()
    with transaction(request) as connection:
        return [enqueue_investigation(connection, actor, id, key, Selection(sources=selection.sources))
                for id in dict.fromkeys(selection.customer_ids)]


@router.get("/investigations/{id}")
def investigation_detail(request: Request, id: str, actor: Actor):
    with transaction(request) as connection:
        return get(connection, db.investigations, actor.tenant, id)


def investigate(connection, job):
    tenant, customer = job["tenant_id"], job["target"]
    prediction = get(connection, db.predictions, tenant, job["payload"]["prediction_id"])
    if prediction["model_version"] != ml.version:
        raise RuntimeError("Matching model version unavailable")
    snapshot = get(connection, db.snapshots, tenant, prediction["snapshot_id"])
    as_of = datetime.fromisoformat(job["created_at"])
    earliest = (as_of - timedelta(days=180)).isoformat(timespec="microseconds")
    query = select(db.evidence).where(
        scoped(db.evidence, tenant, customer_id=customer),
        db.evidence.c.source.in_(job["payload"]["sources"]),
        db.evidence.c.occurred_at.between(earliest, job["created_at"]),
        db.evidence.c.created_at <= job["created_at"],
    ).order_by(db.evidence.c.occurred_at.desc(), db.evidence.c.id).limit(50)
    records, provider = prioritize([dict(row) for row in connection.execute(query).mappings()])
    hypotheses = [Hypothesis(
        status="supported_hypothesis", source=row["source"], category=row["category"],
        rationale=f"The {row['source']} record classified as {row['category'].replace('_', ' ')} warrants review as a possible contributor.",
        evidence_ids=[row["id"]],
    ) for row in records]
    if not hypotheses:
        hypotheses.append(Hypothesis(status="insufficient_evidence",
                                      rationale="Available records leave the root cause unverified.", evidence_ids=[]))
    shap = ml.explain(snapshot["attributes"])
    if abs(shap["reconstructed_probability"] - prediction["probability"]) > 1e-5:
        raise RuntimeError("TreeSHAP does not reconstruct stored prediction")
    run = db.insert(connection, db.investigations, tenant_id=tenant, customer_id=customer,
                    prediction_id=prediction["id"], job_id=job["id"], report={
                        "shap": shap, "model_version": ml.version, "provider": provider,
                        "prompt_version": "evidence-priority-v1", "evidence": records,
                        "hypotheses": [item.model_dump() for item in hypotheses],
                        "root_cause": "unverified",
                    })
    return {"investigation_id": run["id"]}
