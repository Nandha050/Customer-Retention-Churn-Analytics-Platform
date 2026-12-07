import os
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from backend import db
from backend.api import Actor, Key, Limit, Offset, latest_predictions, router, transaction
from backend.repository import get, list_rows, scoped, update

POLICY_VERSION = "retention-v1"
CATALOG = {
    "support_escalation": ("support", "high", False),
    "billing_review": ("billing", "high", False),
    "onboarding_help": ("success", "normal", False),
    "plan_review": ("retention", "normal", False),
    "follow_up": ("success", "normal", False),
    "email_draft": ("retention", "normal", True),
    "sms_draft": ("retention", "normal", True),
    "discount_review": ("billing", "normal", True),
    "refund_review": ("billing", "normal", True),
    "subscription_review": ("retention", "normal", True),
}
SOURCE_ACTION = {"support": "support_escalation", "billing": "billing_review",
                 "usage": "onboarding_help", "feedback": "plan_review"}
RATIONALE = {
    "support_escalation": "Have support review the cited service records and determine whether escalation is needed.",
    "billing_review": "Have billing reconcile the cited account records and determine whether a correction is warranted.",
    "onboarding_help": "Review onboarding status with the account team and identify any outstanding setup needs.",
    "plan_review": "Review the customer's feedback and assess account plan fit.",
}


def allowed(tenant):
    import json

    policy = json.loads(os.getenv("CHURN_TENANT_ACTIONS") or "{}")
    default = [name for name, (_, _, external) in CATALOG.items() if not external]
    return set(policy.get(tenant, default)) & CATALOG.keys()


class PlanRequest(BaseModel):
    revise: bool = False
    requested_action: Literal[
        "email_draft", "sms_draft", "discount_review", "refund_review", "subscription_review"
    ] | None = None


class ActionProposal(BaseModel):
    type: str
    owner: str
    urgency: str
    rationale: str
    evidence_ids: list[str]
    eligible: bool
    approval_required: bool = True
    consent_required: bool
    projected_cost: float | None = None
    mode: Literal["internal", "dry_run"]


class Decision(BaseModel):
    consent_reference: str | None = Field(default=None, min_length=1, max_length=128)


class Outcome(BaseModel):
    observed_churn: bool | None = None
    resolution: Literal["open", "resolved", "unresolved"]
    response: Literal["none", "accepted", "declined", "no_response"] = "none"
    notes: str = Field(default="", max_length=2000)


def log(connection, actor, id, event, **details):
    db.insert(connection, db.audit, tenant_id=actor.tenant, action_id=id,
              actor=actor.user, event=event, details=details)


def plan_detail(connection, tenant, id):
    plan = get(connection, db.plans, tenant, id)
    return {**plan, "actions": list_rows(connection, db.actions, tenant, plan_id=id)}


@router.post("/investigations/{id}/retention-plan", status_code=201)
def create_plan(request: Request, id: str, actor: Actor, options: PlanRequest | None = None):
    actor.require("operator", "admin")
    options = options or PlanRequest()
    with transaction(request) as connection:
        investigation = get(connection, db.investigations, actor.tenant, id, lock=True)
        versions = list_rows(connection, db.plans, actor.tenant, investigation_id=id, limit=1)
        if versions and not options.revise:
            return plan_detail(connection, actor.tenant, versions[0]["id"])
        hypotheses = investigation["report"]["hypotheses"]
        recommendations = {}
        for hypothesis in hypotheses:
            name = SOURCE_ACTION.get(hypothesis["source"], "follow_up")
            if name == "follow_up":
                tenure = next(item for item in investigation["report"]["shap"]["factors"] if item["feature"] == "tenure")
                if tenure["value"] <= 3 and tenure["contribution"] > 0:
                    name = "onboarding_help"
            recommendations.setdefault(name, []).extend(hypothesis["evidence_ids"])
        if options.requested_action:
            recommendations[options.requested_action] = [
                id for hypothesis in hypotheses for id in hypothesis["evidence_ids"]
            ]
        plan = db.insert(connection, db.plans, tenant_id=actor.tenant, investigation_id=id,
                         policy_version=POLICY_VERSION, revision=versions[0]["revision"] + 1 if versions else 1)
        for name, citations in recommendations.items():
            owner, urgency, external = CATALOG[name]
            proposal = ActionProposal(
                type=name, owner=owner, urgency=urgency, evidence_ids=citations,
                rationale=RATIONALE.get(name, "Review account needs and gather direct evidence about the unverified churn risk."),
                eligible=name in allowed(actor.tenant), consent_required=external,
                mode="dry_run" if external else "internal", projected_cost=None if external else 0,
            )
            action = db.insert(connection, db.actions, tenant_id=actor.tenant, plan_id=plan["id"],
                               status="awaiting_approval", proposal=proposal.model_dump())
            log(connection, actor, action["id"], "proposed", status=action["status"], policy=POLICY_VERSION)
        return plan_detail(connection, actor.tenant, plan["id"])


@router.get("/plans/{id}")
def read_plan(request: Request, id: str, actor: Actor):
    with transaction(request) as connection:
        return plan_detail(connection, actor.tenant, id)


def decide(request, id, actor, decision, consent_reference=None):
    actor.require("approver", "admin")
    with transaction(request) as connection:
        action = get(connection, db.actions, actor.tenant, id, lock=True)
        previous = list_rows(connection, db.approvals, actor.tenant, action_id=id, limit=1)
        if previous and previous[0]["decision"] == decision:
            return action
        if action["status"] != "awaiting_approval":
            raise HTTPException(409, "Action has already left approval")
        proposal = action["proposal"]
        if decision == "approved":
            if not proposal["eligible"] or proposal["type"] not in allowed(actor.tenant):
                raise HTTPException(409, "Tenant policy disallows this action")
            if proposal["consent_required"] and not (consent_reference and consent_reference.strip()):
                raise HTTPException(409, "Recorded consent reference required")
        db.insert(connection, db.approvals, tenant_id=actor.tenant, action_id=id,
                  actor=actor.user, decision=decision, role=actor.role)
        log(connection, actor, id, decision, consent_reference=consent_reference)
        update(connection, db.actions, actor.tenant, id, status=decision)
        return {**action, "status": decision}


@router.post("/actions/{id}/approve")
def approve(request: Request, id: str, actor: Actor, decision: Decision | None = None):
    return decide(request, id, actor, "approved", decision.consent_reference if decision else None)


@router.post("/actions/{id}/reject")
def reject(request: Request, id: str, actor: Actor):
    return decide(request, id, actor, "rejected")


@router.post("/actions/{id}/execute")
def execute(request: Request, id: str, actor: Actor, key: Key):
    actor.require("operator", "admin")
    with transaction(request) as connection:
        action = get(connection, db.actions, actor.tenant, id, lock=True)
        previous = list_rows(connection, db.executions, actor.tenant, action_id=id, limit=1)
        if previous:
            return previous[0]
        if action["status"] != "approved":
            raise HTTPException(409, "Action requires approval")
        proposal = action["proposal"]
        if not proposal["eligible"] or proposal["type"] not in allowed(actor.tenant):
            raise HTTPException(409, "Tenant policy disallows this action")
        approvals = list_rows(connection, db.approvals, actor.tenant, action_id=id, limit=1)
        if not approvals or approvals[0]["decision"] != "approved":
            raise HTTPException(409, "Approval record required")
        if proposal["consent_required"]:
            check = list_rows(connection, db.audit, actor.tenant, action_id=id, event="approved", limit=1)
            if not check or not check[0]["details"].get("consent_reference"):
                raise HTTPException(409, "Recorded consent reference required")
        log(connection, actor, id, "executing", mode=proposal["mode"])
        if proposal["mode"] == "dry_run":
            status = "dry_run"
            result = {"integration": "mock", "simulated_action": proposal["type"]}
        else:
            status = "succeeded"
            due = datetime.now(timezone.utc) + timedelta(days=1 if proposal["urgency"] == "high" else 3)
            task = db.insert(connection, db.tasks, tenant_id=actor.tenant, action_id=id,
                             owner=proposal["owner"], due_at=due.isoformat(timespec="microseconds"))
            result = {"integration": "internal", "task_id": task["id"], "due_at": task["due_at"]}
        execution = db.insert(connection, db.executions, tenant_id=actor.tenant, action_id=id,
                              key=key, status=status, result=result)
        update(connection, db.actions, actor.tenant, id, status=status)
        log(connection, actor, id, status, execution_id=execution["id"])
        return execution


@router.get("/actions/{id}")
def read_action(request: Request, id: str, actor: Actor, limit: Limit = 100, offset: Offset = 0):
    with transaction(request) as connection:
        action = get(connection, db.actions, actor.tenant, id)
        for table in (db.approvals, db.executions, db.tasks):
            action[table.name] = list_rows(connection, table, actor.tenant, action_id=id)
        for table in (db.audit, db.outcomes):
            action[table.name] = list_rows(connection, table, actor.tenant, action_id=id, limit=limit, offset=offset)
        return action


@router.post("/actions/{id}/outcomes", status_code=201)
def record_outcome(request: Request, id: str, actor: Actor, observation: Outcome):
    actor.require("operator", "admin")
    with transaction(request) as connection:
        action = get(connection, db.actions, actor.tenant, id, lock=True)
        if action["status"] != "succeeded":
            raise HTTPException(409, "A completed internal action is required")
        result = db.insert(connection, db.outcomes, tenant_id=actor.tenant, action_id=id,
                           actor=actor.user, observation=observation.model_dump())
        if observation.resolution == "resolved":
            connection.execute(db.tasks.update().where(scoped(db.tasks, actor.tenant, action_id=id)).values(status="closed"))
        log(connection, actor, id, "outcome_recorded", outcome_id=result["id"])
        return result


@router.get("/tasks")
def tasks_due(request: Request, actor: Actor, limit: Limit = 100, offset: Offset = 0, due_only: bool = False):
    with transaction(request) as connection:
        query = select(db.tasks).where(scoped(db.tasks, actor.tenant, status="open"))
        if due_only:
            query = query.where(db.tasks.c.due_at <= db.now())
        return [dict(row) for row in connection.execute(
            query.order_by(db.tasks.c.due_at, db.tasks.c.id).limit(limit).offset(offset)
        ).mappings()]


@router.get("/analytics/overview")
def overview(request: Request, actor: Actor):
    latest = latest_predictions(actor.tenant)
    with transaction(request) as connection:
        risks = dict(connection.execute(select(latest.c.prediction, func.count()).group_by(latest.c.prediction)).all())
        table = db.outcomes
        churn = table.c.observation["observed_churn"].as_boolean()
        observed = dict(connection.execute(
            select(churn, func.count()).where(scoped(table, actor.tenant)).group_by(churn)
        ).all())
    return {"latest_predictions": {"churn": risks.get(1, 0), "stay": risks.get(0, 0)},
            "outcome_observations": {"churn": observed.get(True, 0), "stay": observed.get(False, 0),
                                     "unknown": observed.get(None, 0)},
            "incremental_retention": None}
