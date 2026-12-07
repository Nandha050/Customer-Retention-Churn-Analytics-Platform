import os
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    JSON, Column, Float, ForeignKey, ForeignKeyConstraint, Integer,
    LargeBinary, MetaData, String, Table, UniqueConstraint, create_engine, event,
)

metadata = MetaData()


def now():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def uid():
    return str(uuid4())


def field(name, kind=String, **kwargs):
    return Column(name, kind, nullable=False, **kwargs)


tenants = Table("tenants", metadata, field("id", primary_key=True))
users = Table("users", metadata, field("id", primary_key=True))
memberships = Table(
    "memberships", metadata,
    Column("tenant_id", ForeignKey("tenants.id"), primary_key=True),
    Column("user_id", ForeignKey("users.id"), primary_key=True),
    field("role"),
)


def entity(name, *columns):
    return Table(
        name, metadata,
        field("id", primary_key=True, default=uid),
        Column("tenant_id", ForeignKey("tenants.id"), nullable=False, index=True),
        field("created_at", default=now),
        *columns,
        UniqueConstraint("tenant_id", "id"),
    )


def ref(column, target):
    return ForeignKeyConstraint(["tenant_id", column], [f"{target}.tenant_id", f"{target}.id"])


datasets = entity(
    "datasets", field("filename"), field("checksum"), field("content", LargeBinary),
    field("mapping", JSON), field("revision", Integer, default=1),
    Column("owner", ForeignKey("users.id"), nullable=False),
    UniqueConstraint("tenant_id", "checksum"),
)
jobs = entity(
    "jobs", field("kind"), field("target"), field("key"),
    field("status", default="queued", index=True), field("payload", JSON),
    field("result", JSON, default=dict), field("attempts", Integer, default=0),
    UniqueConstraint("tenant_id", "kind", "target", "key"),
)
customers = entity(
    "customers", field("external_id"), UniqueConstraint("tenant_id", "external_id")
)
snapshots = entity(
    "snapshots", field("customer_id", index=True), field("dataset_id"),
    field("job_id"), field("row_number", Integer), field("attributes", JSON),
    ref("customer_id", "customers"), ref("dataset_id", "datasets"), ref("job_id", "jobs"),
    UniqueConstraint("tenant_id", "job_id", "row_number"),
    UniqueConstraint("tenant_id", "customer_id", "id"),
)
predictions = entity(
    "predictions", field("customer_id", index=True), field("snapshot_id", unique=True),
    field("model_version"), field("probability", Float), field("prediction", Integer),
    field("threshold", Float),
    ForeignKeyConstraint(
        ["tenant_id", "customer_id", "snapshot_id"],
        ["snapshots.tenant_id", "snapshots.customer_id", "snapshots.id"],
    ),
    UniqueConstraint("tenant_id", "customer_id", "id"),
)
evidence = entity(
    "evidence", field("customer_id", index=True), field("source"), field("source_id"),
    field("occurred_at"), field("category"), field("description"), field("provenance"),
    ref("customer_id", "customers"),
    UniqueConstraint("tenant_id", "customer_id", "source", "source_id"),
)
investigations = entity(
    "investigations", field("customer_id", index=True), field("prediction_id"), field("job_id", unique=True),
    field("report", JSON), ref("job_id", "jobs"),
    ForeignKeyConstraint(
        ["tenant_id", "customer_id", "prediction_id"],
        ["predictions.tenant_id", "predictions.customer_id", "predictions.id"],
    ),
)
plans = entity(
    "plans", field("investigation_id", index=True), field("policy_version"),
    field("revision", Integer), ref("investigation_id", "investigations"),
    UniqueConstraint("tenant_id", "investigation_id", "revision"),
)
actions = entity(
    "actions", field("plan_id", index=True), field("status"), field("proposal", JSON),
    ref("plan_id", "plans"),
)
approvals = entity(
    "approvals", field("action_id", unique=True), field("actor"), field("decision"),
    field("role"), ref("action_id", "actions"),
)
executions = entity(
    "executions", field("action_id", unique=True), field("key"), field("status"),
    field("result", JSON), ref("action_id", "actions"),
)
audit = entity(
    "audit", field("action_id", index=True), field("actor"), field("event"),
    field("details", JSON), ref("action_id", "actions"),
)
outcomes = entity(
    "outcomes", field("action_id", index=True), field("actor"), field("observation", JSON),
    ref("action_id", "actions"),
)
tasks = entity(
    "tasks", field("action_id", unique=True), field("due_at"), field("owner"),
    field("status", default="open"), ref("action_id", "actions"),
)


def make_engine(url=None):
    url = url or os.environ["DATABASE_URL"]
    engine = create_engine(url, pool_pre_ping=True)
    if engine.dialect.name == "sqlite":
        if os.getenv("CHURN_TEST_SQLITE") != "1":
            raise RuntimeError("SQLite is available only in explicit test mode")

        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
    return engine


def insert(connection, table, **values):
    return dict(connection.execute(table.insert().values(**values).returning(*table.c)).mappings().one())
