import io
import json
import os
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from backend import db, ingestion, investigation, ml
from backend.jobs import process_one
from backend.main import app

CSV = Path("examples/customers.csv").read_bytes()
API = "/api/v1"


@pytest.fixture
def database_url(tmp_path, monkeypatch):
    postgres = os.getenv("CHURN_TEST_POSTGRES_URL")
    if not postgres:
        monkeypatch.setenv("CHURN_TEST_SQLITE", "1")
        yield f"sqlite:///{(tmp_path / 'test.sqlite').as_posix()}"
        return
    schema = "test_" + uuid4().hex
    engine = create_engine(postgres)
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    try:
        url = make_url(postgres).update_query_dict({"options": f"-csearch_path={schema}"})
        yield url.render_as_string(hide_password=False)
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()


@pytest.fixture
def client(database_url, monkeypatch):
    monkeypatch.setenv("CHURN_DISABLE_WORKER", "1")
    monkeypatch.setenv("DATABASE_URL", database_url)
    identities = {"operator": ("a", "operator"), "approver": ("a", "approver"),
                  "foreign": ("b", "admin")}
    monkeypatch.setenv("CHURN_API_KEYS", json.dumps({
        sha256(token.encode()).hexdigest(): dict(tenant=tenant, user=token, role=role)
        for token, (tenant, role) in identities.items()
    }))
    config = Config("alembic.ini")
    command.upgrade(config, "head")
    with TestClient(app, headers=auth("operator")) as session:
        yield session


def auth(token):
    return {"Authorization": f"Bearer {token}"}


def upload(client, filename="customers.csv", data=CSV, path="/datasets/upload"):
    return client.post(API + path, files={"file": (filename, data)})


def post(client, path, key, **kwargs):
    return client.post(API + path, headers={"Idempotency-Key": key}, **kwargs)


def import_customers(client, filename="customers.csv", data=CSV):
    response = upload(client, filename, data)
    assert response.status_code == 201, response.text
    dataset = response.json()
    assert (dataset["valid"], dataset["invalid"]) == (3, 1), dataset
    route = f"/datasets/{dataset['id']}/score"
    job = post(client, route, "score").json()["id"]
    assert post(client, route, "score").json()["id"] == job
    assert process_one(app.state.engine)
    status = client.get(f"{API}/jobs/{job}").json()
    assert status["status"] == "partial_completed", status
    assert status["result"]["errors"][0]["row"] == 5
    assert status["result"]["scored"] == 3
    rows = client.get(f"{API}/jobs/{job}/predictions").json()
    assert [row["row_number"] for row in rows] == [2, 3, 4]
    assert rows[0]["probability"] == pytest.approx(0.79128236)
    export = client.get(f"{API}/jobs/{job}/predictions?format=csv")
    assert export.headers["content-type"].startswith("text/csv")
    assert "CUST-001" in export.text
    return {row["external_id"]: row["customer_id"] for row in rows}


def test_legacy_parity(client):
    fixture = dict(zip(ml.features, ["Month-to-month", 3, "Fiber optic", 89.5, "No", 268.5,
                                    "Yes", "Electronic check", "No", "Yes"]))
    assert client.post("/predict", json=fixture).json()["churn_probability"] == 0.7913
    assert client.post("/predict", json=fixture).json()["churn_prediction"] == 1
    assert client.get("/ready").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    assert len(inspect(app.state.engine).get_table_names()) == len(db.metadata.tables) + 1


@pytest.mark.parametrize("filename", ["customers.csv", "customers.xlsx"])
def test_import(client, filename):
    ids = import_customers(client, filename, Path(f"examples/{filename}").read_bytes())
    items = client.get(API + "/customers").json()
    assert [item["probability"] for item in items] == sorted(
        (item["probability"] for item in items), reverse=True
    )
    assert client.get(f"{API}/customers/{ids['CUST-001']}", headers=auth("foreign")).status_code == 404
    assert client.get(API + "/customers", headers=auth("foreign")).json() == []
    assert client.get(API + "/customers", headers={"Authorization": ""}).status_code == 401


def test_bad_uploads_mapping_and_duplicates(client, monkeypatch):
    assert upload(client, data=b'customerID,Contract\n"unterminated').status_code == 422
    assert upload(client, "broken.xlsx", b"not a workbook").status_code == 422
    changed = CSV.replace(b"customerID,", b"account,")
    dataset = upload(client, data=changed).json()
    assert dataset["status"] == "mapping_required"
    mapping = {name: name for name in ingestion.COLUMNS}
    mapping["customerID"] = "account"
    path = f"{API}/datasets/{dataset['id']}/map"
    assert client.post(path, json=mapping).json()["valid"] == 3
    duplicate = upload(client, data=CSV + CSV.splitlines()[1] + b"\n").json()
    assert duplicate["errors"][-1]["reason"] == "Duplicate customerID"
    wb = Workbook()
    wb.active.append(CSV.decode().splitlines()[0].split(","))
    wb.active.append(["=1+1", *CSV.decode().splitlines()[1].split(",")[1:]])
    stream = io.BytesIO()
    wb.save(stream)
    assert upload(client, "formula.xlsx", stream.getvalue()).json()["invalid"] == 1
    monkeypatch.setattr(ingestion, "MAX_BYTES", 1)
    assert upload(client).status_code == 413
    upload_response = upload(client, data=b"x" * 70_000)
    assert upload_response.status_code == 413
    assert upload_response.headers.get("X-Request-ID")


def run_investigation(client, customer, key):
    response = post(client, f"/customers/{customer}/investigations", key)
    assert response.status_code == 202, response.text
    assert process_one(app.state.engine)
    job = client.get(API + "/jobs/" + response.json()["id"]).json()
    assert job["status"] == "completed", job
    id = job["result"]["investigation_id"]
    return client.get(f"{API}/investigations/{id}").json()


def test_customer_workflow(client, monkeypatch):
    ids = import_customers(client)
    first, second = ids["CUST-001"], ids["CUST-002"]
    unknown = run_investigation(client, first, "no-evidence")["report"]
    assert unknown["hypotheses"][0]["status"] == "insufficient_evidence"
    assert unknown["shap"]["reconstructed_probability"] == pytest.approx(0.79128236)
    stamp = datetime.now(timezone.utc).isoformat()
    raw = Path("examples/evidence.csv").read_bytes().replace(b"2026-11-01T00:00:00Z", stamp.encode())
    citations = upload(client, "evidence.csv", raw, "/evidence/upload").json()["evidence_ids"]
    assert len(citations) == 2
    monkeypatch.setenv("CHURN_TENANT_ACTIONS", '{"a":["support_escalation","billing_review","refund_review"]}')
    actions = []
    for customer, citation, action_type in zip((first, second), citations, ("support_escalation", "billing_review")):
        run = run_investigation(client, customer, "with-evidence")
        report = run["report"]
        assert [record["id"] for record in report["evidence"]] == [citation]
        assert report["hypotheses"][0]["evidence_ids"] == [citation]
        assert report["hypotheses"][0]["status"] == "supported_hypothesis"
        plan = client.post(f"{API}/investigations/{run['id']}/retention-plan",
                           json={"requested_action": "refund_review"}).json()
        actions.append({item["proposal"]["type"]: item["id"] for item in plan["actions"]})
        assert action_type in actions[-1]
    action = actions[0]["support_escalation"]
    refund = actions[0]["refund_review"]
    assert post(client, f"/actions/{action}/execute", "execute").status_code == 409
    assert client.post(f"{API}/actions/{action}/approve").status_code == 403
    assert client.post(f"{API}/actions/{refund}/approve", headers=auth("approver")).status_code == 409
    assert client.post(f"{API}/actions/{refund}/approve", headers=auth("approver"),
                       json={"consent_reference": "consent-record-1"}).status_code == 200
    assert post(client, f"/actions/{refund}/execute", "refund").json()["status"] == "dry_run"
    assert client.post(f"{API}/actions/{action}/approve", headers=auth("approver")).status_code == 200
    execution = post(client, f"/actions/{action}/execute", "execute").json()
    assert execution["status"] == "succeeded"
    assert post(client, f"/actions/{action}/execute", "duplicate").json()["id"] == execution["id"]
    assert client.post(f"{API}/actions/{action}/outcomes",
                       json={"resolution": "resolved", "observed_churn": False}).status_code == 201
    detail = client.get(f"{API}/actions/{action}").json()
    assert len(detail["tasks"]) == 1 and detail["tasks"][0]["status"] == "closed"
    assert len(detail["audit"]) == 5 and len(detail["outcomes"]) == 1
    assert client.get(API + "/analytics/overview").json()["outcome_observations"]["stay"] == 1


def test_job_retry(client, monkeypatch):
    dataset = upload(client).json()
    job = post(client, f"/datasets/{dataset['id']}/score", "retry").json()
    original = ml.probabilities

    def unavailable(records):
        raise RuntimeError

    monkeypatch.setattr(ml, "probabilities", unavailable)
    assert process_one(app.state.engine)
    assert client.get(API + "/jobs/" + job["id"]).json()["attempts"] == 1
    assert client.get(API + "/customers").json() == []
    monkeypatch.setattr(ml, "probabilities", original)
    assert process_one(app.state.engine)
    assert len(client.get(API + "/customers").json()) == 3


def test_bulk_and_rejection(client):
    ids = import_customers(client)
    response = post(client, "/investigations/bulk", "selected",
                    json={"customer_ids": [ids["CUST-001"], ids["CUST-002"], ids["CUST-001"]]})
    assert response.status_code == 202
    jobs = response.json()
    assert len(jobs) == 2
    for _ in jobs:
        assert process_one(app.state.engine)
    job = client.get(API + "/jobs/" + jobs[0]["id"]).json()
    id = job["result"]["investigation_id"]
    assert client.get(f"{API}/investigations/{id}", headers=auth("foreign")).status_code == 404
    plan = client.post(f"{API}/investigations/{id}/retention-plan", json={"requested_action": "email_draft"}).json()
    actions = {action["proposal"]["type"]: action["id"] for action in plan["actions"]}
    assert client.post(f"{API}/actions/{actions['email_draft']}/approve", headers=auth("approver"),
                       json={"consent_reference": "consent"}).status_code == 409
    for action in actions.values():
        assert client.post(f"{API}/actions/{action}/reject", headers=auth("approver")).status_code == 200
        assert post(client, f"/actions/{action}/execute", "blocked").status_code == 409


def test_missing_model_and_bad_provider(client, monkeypatch):
    monkeypatch.setattr(ml, "model", None)
    assert client.get("/ready").status_code == 503
    assert client.get(API + "/model/info").status_code == 503
    monkeypatch.setenv("CHURN_LLM_PROVIDER", "http")
    monkeypatch.setenv("CHURN_LLM_URL", "https://example.invalid")
    monkeypatch.setenv("CHURN_LLM_TOKEN", "mock")
    monkeypatch.setenv("CHURN_LLM_MODEL", "mock")

    class Response:
        def raise_for_status(self):
            pass

        def json(self):
            return {"evidence_ids": ["fabricated"]}

    monkeypatch.setattr(investigation.httpx, "post", lambda *args, **kwargs: Response())
    records = [{"source": "support", "category": "repeat_issue"}]
    assert investigation.prioritize(records) == (records, "deterministic-v1")


def test_background_worker(client, monkeypatch):
    monkeypatch.delenv("CHURN_DISABLE_WORKER")
    dataset = upload(client).json()
    job = post(client, f"/datasets/{dataset['id']}/score", "background").json()
    entered, release = Event(), Event()
    original = ml.probabilities

    def pause_before_scoring(records):
        entered.set()
        if not release.wait(timeout=10):
            raise RuntimeError("Test worker was not released")
        return original(records)

    monkeypatch.setattr(ml, "probabilities", pause_before_scoring)
    worker = app.state.worker
    worker.start()
    try:
        assert entered.wait(timeout=10)
        active = client.get(f"{API}/jobs/{job['id']}").json()
        assert active["status"] == "running"
        assert active["progress"] == {"total": 4, "processed": 1, "invalid": 1, "scored": 0}
        release.set()
        deadline = monotonic() + 10
        while monotonic() < deadline:
            status = client.get(f"{API}/jobs/{job['id']}").json()
            if status["status"] == "partial_completed":
                break
            sleep(0.1)
        assert status["result"]["scored"] == 3
    finally:
        release.set()
        worker.stop()
