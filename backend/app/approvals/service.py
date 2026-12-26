from datetime import datetime, timedelta, timezone
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.gateway.gateway import SecurityGateway, canonical_args_hash
from app.guardrails.engine import GuardrailsEngine
from app.models import Agent, ApprovalRequest, Execution, User
from app.observability.tracer import (
    finalize_execution,
    record_security_event,
    record_trace_event,
)
from app.tools.enterprise_tools import execute_enterprise_tool


class ApprovalService:
    """
    Durable Human-in-the-Loop approval workflow.
    Enforces server-side RBAC, expiry, argument immutability via SHA-256 hash, and single-execution idempotency.
    """

    def __init__(self) -> None:
        self.gateway = SecurityGateway()
        self.guardrails = GuardrailsEngine()

    def create_approval_request(
        self,
        db: Session,
        execution: Execution,
        agent: Agent,
        user_id: Optional[str],
        tool_name: str,
        tool_arguments: dict,
        risk_level: str,
        risk_reason: str,
        ttl_hours: int = 24,
    ) -> ApprovalRequest:
        args_hash = canonical_args_hash(tool_arguments)
        req = ApprovalRequest(
            execution_id=execution.id,
            agent_id=agent.id,
            requested_by_user_id=user_id,
            tool_name=tool_name,
            tool_arguments=tool_arguments,
            arguments_hash=args_hash,
            requested_action=f"Execute {tool_name} with arguments {tool_arguments}",
            risk_level=risk_level.lower(),
            risk_reason=risk_reason,
            status="PENDING",
            expires_at=datetime.now(timezone.utc) + timedelta(hours=ttl_hours),
        )
        db.add(req)
        db.commit()
        db.refresh(req)
        return req

    @staticmethod
    def _ensure_aware(dt: datetime) -> datetime:
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt

    def approve(
        self,
        db: Session,
        approval_id: str,
        reviewer: User,
        review_note: Optional[str] = None,
    ) -> ApprovalRequest:
        if reviewer.role not in ("admin", "operator"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only admin or operator roles may approve actions.",
            )

        req = db.query(ApprovalRequest).filter_by(id=approval_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="Approval request not found.")

        if req.executed_once or req.status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Approval request is already '{req.status}' and cannot be replayed.",
            )

        now = datetime.now(timezone.utc)
        if self._ensure_aware(req.expires_at) <= now:
            req.status = "EXPIRED"
            req.reviewed_at = now
            req.reviewer_id = reviewer.id
            req.review_note = review_note or "Approval request expired before review."
            execution = db.query(Execution).filter_by(id=req.execution_id).first()
            if execution:
                finalize_execution(
                    db,
                    execution,
                    status="BLOCKED",
                    final_response="Execution cancelled: human approval request expired.",
                )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_410_GONE,
                detail="Approval request has expired.",
            )

        # Immutable argument integrity check
        current_hash = canonical_args_hash(req.tool_arguments)
        if current_hash != req.arguments_hash:
            req.status = "REJECTED"
            req.reviewed_at = now
            req.reviewer_id = reviewer.id
            req.review_note = "Invalidated: tool arguments changed after approval creation."
            record_security_event(
                db,
                category="POLICY_VIOLATION",
                severity="CRITICAL",
                action_taken="BLOCKED",
                component="ApprovalService",
                description="Detected modified tool arguments on pending approval request; approval invalidated.",
                execution_id=req.execution_id,
                agent_id=req.agent_id,
                user_id=reviewer.id,
                evidence={"expected_hash": req.arguments_hash, "actual_hash": current_hash},
            )
            execution = db.query(Execution).filter_by(id=req.execution_id).first()
            if execution:
                finalize_execution(
                    db,
                    execution,
                    status="BLOCKED",
                    final_response="Execution blocked: approved tool arguments were tampered with.",
                )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Tool arguments changed after request creation; approval invalidated.",
            )

        execution = db.query(Execution).filter_by(id=req.execution_id).first()
        agent = db.query(Agent).filter_by(id=req.agent_id).first()
        if not execution or not agent:
            raise HTTPException(status_code=404, detail="Associated execution or agent not found.")

        # Re-validate via SecurityGateway before executing (no policy bypass)
        arg_errors = self.gateway._validate_arguments(db, req.tool_name, req.tool_arguments)
        if arg_errors:
            raise HTTPException(status_code=400, detail="; ".join(arg_errors))

        # Mark approved & lock single execution before running tool
        req.status = "APPROVED"
        req.reviewer_id = reviewer.id
        req.review_note = review_note or "Approved by authorized reviewer."
        req.reviewed_at = now
        req.executed_once = True
        db.commit()

        record_trace_event(
            db,
            execution_id=execution.id,
            agent_id=agent.id,
            event_type="APPROVAL_COMPLETED",
            component="ApprovalService",
            status="OK",
            tool_name=req.tool_name,
            policy_outcome="APPROVED",
            risk_level=req.risk_level.upper(),
            metadata_json={"reviewer": reviewer.email, "approval_id": req.id},
        )

        # Execute the approved tool exactly once
        tool_result = execute_enterprise_tool(
            db,
            tool_name=req.tool_name,
            arguments=req.tool_arguments,
            execution_id=execution.id,
            approval_request_id=req.id,
        )

        record_trace_event(
            db,
            execution_id=execution.id,
            agent_id=agent.id,
            event_type="TOOL_EXECUTED",
            component="EnterpriseToolRunner",
            status="OK" if tool_result.get("ok") else "ERROR",
            tool_name=req.tool_name,
            policy_outcome="ALLOW",
            metadata_json={"tool_result": tool_result, "approved_by": reviewer.email},
        )

        raw_response = tool_result.get("message") or str(tool_result)
        out_guard = self.guardrails.inspect_and_redact_output(raw_response)
        final_text = out_guard.sanitized_text or raw_response

        record_trace_event(
            db,
            execution_id=execution.id,
            agent_id=agent.id,
            event_type="OUTPUT_VALIDATED",
            component="GuardrailsEngine",
            status="OK",
            policy_outcome=out_guard.action,
            metadata_json={"redactions_count": out_guard.redactions_count},
        )

        execution.tool_calls_count += 1
        execution.policy_decision = "APPROVED_AND_EXECUTED"
        finalize_execution(
            db,
            execution,
            status="COMPLETED" if tool_result.get("ok") else "FAILED",
            final_response=final_text,
            duration_ms=execution.total_duration_ms,
        )
        record_trace_event(
            db,
            execution_id=execution.id,
            agent_id=agent.id,
            event_type="EXECUTION_COMPLETED",
            component="AgentRuntime",
            status="OK",
            metadata_json={"resumed_from_approval": req.id},
        )

        db.refresh(req)
        return req

    def reject(
        self,
        db: Session,
        approval_id: str,
        reviewer: User,
        review_note: Optional[str] = None,
    ) -> ApprovalRequest:
        if reviewer.role not in ("admin", "operator"):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only admin or operator roles may reject actions.",
            )

        req = db.query(ApprovalRequest).filter_by(id=approval_id).first()
        if not req:
            raise HTTPException(status_code=404, detail="Approval request not found.")
        if req.status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Approval request is already '{req.status}'.",
            )

        now = datetime.now(timezone.utc)
        req.status = "REJECTED"
        req.reviewer_id = reviewer.id
        req.review_note = review_note or "Rejected by authorized reviewer."
        req.reviewed_at = now
        db.commit()

        execution = db.query(Execution).filter_by(id=req.execution_id).first()
        if execution:
            record_trace_event(
                db,
                execution_id=execution.id,
                agent_id=req.agent_id,
                event_type="APPROVAL_REJECTED",
                component="ApprovalService",
                status="BLOCKED",
                tool_name=req.tool_name,
                policy_outcome="REJECTED",
                risk_level=req.risk_level.upper(),
                metadata_json={"reviewer": reviewer.email, "reason": req.review_note},
            )
            record_security_event(
                db,
                category="POLICY_VIOLATION",
                severity="MEDIUM",
                action_taken="BLOCKED",
                component="ApprovalService",
                description=f"Reviewer {reviewer.email} rejected proposed tool '{req.tool_name}'.",
                execution_id=execution.id,
                agent_id=req.agent_id,
                user_id=reviewer.id,
                evidence={"approval_id": req.id, "tool_name": req.tool_name},
            )
            execution.policy_decision = "REJECTED"
            finalize_execution(
                db,
                execution,
                status="BLOCKED",
                final_response=f"Action '{req.tool_name}' was rejected by human reviewer ({req.review_note}).",
                duration_ms=execution.total_duration_ms,
            )

        db.refresh(req)
        return req
