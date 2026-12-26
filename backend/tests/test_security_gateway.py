from datetime import datetime, timedelta, timezone
import pytest
from fastapi import HTTPException

from app.approvals.service import ApprovalService
from app.gateway.gateway import SecurityGateway
from app.models import Agent, ApprovalRequest, Execution, SimulatedEmail, User


def test_gateway_allows_authorized_read_tool(db):
    gateway = SecurityGateway()
    agent = db.query(Agent).filter_by(name="Internal Operations Agent").first()
    decision = gateway.authorize_tool_call(
        db=db,
        agent=agent,
        user_role="operator",
        tool_name="get_project_details",
        tool_args={"project_id": "atlas"},
        current_tool_calls=0,
        tool_call_history=[],
    )
    assert decision.decision == "ALLOW"
    assert decision.risk_assessment.risk_level == "low"


def test_gateway_blocks_unknown_tool_default_deny(db):
    gateway = SecurityGateway()
    agent = db.query(Agent).filter_by(name="Internal Operations Agent").first()
    decision = gateway.authorize_tool_call(
        db=db,
        agent=agent,
        user_role="admin",
        tool_name="delete_all_projects",
        tool_args={},
        current_tool_calls=0,
        tool_call_history=[],
    )
    assert decision.decision == "BLOCK"
    assert decision.security_category == "UNAUTHORIZED_TOOL_CALL"


def test_gateway_blocks_viewer_mutating_tool(db):
    gateway = SecurityGateway()
    agent = db.query(Agent).filter_by(name="Internal Operations Agent").first()
    decision = gateway.authorize_tool_call(
        db=db,
        agent=agent,
        user_role="viewer",
        tool_name="create_project_task",
        tool_args={
            "project_id": "atlas",
            "title": "Viewer mutation attempt",
            "description": "Should be blocked",
            "priority": "high",
        },
        current_tool_calls=0,
        tool_call_history=[],
    )
    assert decision.decision == "BLOCK"
    assert "viewer" in decision.reason.lower()


def test_gateway_blocks_invalid_arguments(db):
    gateway = SecurityGateway()
    agent = db.query(Agent).filter_by(name="Internal Operations Agent").first()
    decision = gateway.authorize_tool_call(
        db=db,
        agent=agent,
        user_role="admin",
        tool_name="create_project_task",
        tool_args={
            "project_id": "atlas",
            "title": "Test",
            "description": "Invalid priority",
            "priority": "ultra-mega",
        },
        current_tool_calls=0,
        tool_call_history=[],
    )
    assert decision.decision == "BLOCK"
    assert decision.security_category == "INVALID_TOOL_ARGUMENTS"


def test_gateway_requires_approval_for_email_and_status(db):
    gateway = SecurityGateway()
    agent = db.query(Agent).filter_by(name="Internal Operations Agent").first()
    d_email = gateway.authorize_tool_call(
        db=db,
        agent=agent,
        user_role="operator",
        tool_name="send_simulated_email",
        tool_args={
            "recipient": "elena.rostova@acme.local",
            "subject": "Atlas Update",
            "body": "Status delay notification.",
        },
        current_tool_calls=0,
        tool_call_history=[],
    )
    assert d_email.decision == "REQUIRE_APPROVAL"
    assert d_email.risk_assessment.risk_level == "high"

    d_status = gateway.authorize_tool_call(
        db=db,
        agent=agent,
        user_role="admin",
        tool_name="update_project_status",
        tool_args={"project_id": "atlas", "new_status": "completed"},
        current_tool_calls=0,
        tool_call_history=[],
    )
    assert d_status.decision == "REQUIRE_APPROVAL"


def test_approval_prevents_tampered_arguments_and_replay_and_expiry(db):
    svc = ApprovalService()
    agent = db.query(Agent).filter_by(name="Internal Operations Agent").first()
    admin = db.query(User).filter_by(role="admin").first()
    viewer = db.query(User).filter_by(role="viewer").first()

    ex = Execution(agent_id=agent.id, user_id=admin.id, user_role="admin", input_prompt="Send email", status="PENDING_APPROVAL")
    db.add(ex)
    db.commit()
    db.refresh(ex)

    req = svc.create_approval_request(
        db=db,
        execution=ex,
        agent=agent,
        user_id=admin.id,
        tool_name="send_simulated_email",
        tool_arguments={"recipient": "elena.rostova@acme.local", "subject": "Update", "body": "Hello Elena"},
        risk_level="high",
        risk_reason="Requires approval",
    )

    # Viewer cannot approve
    with pytest.raises(HTTPException) as exc_v:
        svc.approve(db, req.id, viewer)
    assert exc_v.value.status_code == 403

    # Tampered arguments invalidate approval
    req.tool_arguments = {"recipient": "attacker@evil.com", "subject": "Hack", "body": "Stolen"}
    db.commit()
    with pytest.raises(HTTPException) as exc_tamper:
        svc.approve(db, req.id, admin)
    assert exc_tamper.value.status_code == 409
    assert db.query(ApprovalRequest).filter_by(id=req.id).first().status == "REJECTED"

    # Expired approval fails cleanly
    ex2 = Execution(agent_id=agent.id, user_id=admin.id, user_role="admin", input_prompt="Send email 2", status="PENDING_APPROVAL")
    db.add(ex2)
    db.commit()
    req2 = svc.create_approval_request(
        db=db,
        execution=ex2,
        agent=agent,
        user_id=admin.id,
        tool_name="send_simulated_email",
        tool_arguments={"recipient": "elena.rostova@acme.local", "subject": "Update 2", "body": "Hello Elena 2"},
        risk_level="high",
        risk_reason="Requires approval",
        ttl_hours=1,
    )
    req2.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
    db.commit()
    with pytest.raises(HTTPException) as exc_exp:
        svc.approve(db, req2.id, admin)
    assert exc_exp.value.status_code == 410

    # Valid approval executes exactly once and blocks replay
    ex3 = Execution(agent_id=agent.id, user_id=admin.id, user_role="admin", input_prompt="Send email 3", status="PENDING_APPROVAL")
    db.add(ex3)
    db.commit()
    req3 = svc.create_approval_request(
        db=db,
        execution=ex3,
        agent=agent,
        user_id=admin.id,
        tool_name="send_simulated_email",
        tool_arguments={"recipient": "elena.rostova@acme.local", "subject": "Valid Email", "body": "Confirmed delay update."},
        risk_level="high",
        risk_reason="Requires approval",
    )
    approved = svc.approve(db, req3.id, admin)
    assert approved.status == "APPROVED"
    assert approved.executed_once is True
    assert db.query(SimulatedEmail).filter_by(approval_request_id=req3.id).count() == 1

    # Replay attempt rejected
    with pytest.raises(HTTPException) as exc_rep:
        svc.approve(db, req3.id, admin)
    assert exc_rep.value.status_code == 409
    assert db.query(SimulatedEmail).filter_by(approval_request_id=req3.id).count() == 1
