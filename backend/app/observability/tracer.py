from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy.orm import Session

from app.models import Execution, ModelPricing, SecurityEvent, TraceEvent


def record_trace_event(
    db: Session,
    execution_id: str,
    agent_id: str,
    event_type: str,
    component: str,
    status: str = "OK",
    duration_ms: float = 0.0,
    tool_name: Optional[str] = None,
    policy_outcome: Optional[str] = None,
    risk_level: Optional[str] = None,
    token_usage: Optional[Dict[str, Any]] = None,
    metadata_json: Optional[Dict[str, Any]] = None,
    error_message: Optional[str] = None,
) -> TraceEvent:
    last = (
        db.query(TraceEvent)
        .filter_by(execution_id=execution_id)
        .order_by(TraceEvent.sequence_number.desc())
        .first()
    )
    seq = (last.sequence_number + 1) if last else 1
    ev = TraceEvent(
        execution_id=execution_id,
        agent_id=agent_id,
        sequence_number=seq,
        event_type=event_type,
        component=component,
        status=status,
        duration_ms=round(duration_ms, 2),
        tool_name=tool_name,
        policy_outcome=policy_outcome,
        risk_level=risk_level,
        token_usage=token_usage,
        metadata_json=metadata_json or {},
        error_message=error_message,
        timestamp=datetime.now(timezone.utc),
    )
    db.add(ev)
    db.commit()
    return ev


def record_security_event(
    db: Session,
    category: str,
    severity: str,
    action_taken: str,
    component: str,
    description: str,
    execution_id: Optional[str] = None,
    agent_id: Optional[str] = None,
    user_id: Optional[str] = None,
    evidence: Optional[Dict[str, Any]] = None,
) -> SecurityEvent:
    ev = SecurityEvent(
        execution_id=execution_id,
        agent_id=agent_id,
        user_id=user_id,
        category=category,
        severity=severity.upper(),
        action_taken=action_taken.upper(),
        component=component,
        description=description,
        evidence_json=evidence or {},
        timestamp=datetime.now(timezone.utc),
    )
    db.add(ev)
    db.commit()
    return ev


def calculate_estimated_cost_usd(
    db: Session, model_identifier: str, input_tokens: int, output_tokens: int
) -> Optional[float]:
    """
    Calculates estimated cost only when reliable token usage (>0) and active pricing records exist.
    Returns None if pricing or token usage is unavailable.
    """
    if input_tokens <= 0 and output_tokens <= 0:
        return 0.0
    pricing = (
        db.query(ModelPricing)
        .filter_by(model_identifier=model_identifier, is_active=True)
        .first()
    )
    if not pricing:
        return None
    cost = (input_tokens / 1_000_000.0) * pricing.input_cost_per_1m_usd + (
        output_tokens / 1_000_000.0
    ) * pricing.output_cost_per_1m_usd
    return round(cost, 8)


def finalize_execution(
    db: Session,
    execution: Execution,
    status: str,
    final_response: Optional[str] = None,
    error_message: Optional[str] = None,
    duration_ms: float = 0.0,
) -> Execution:
    execution.status = status
    if final_response is not None:
        execution.final_response = final_response
    if error_message is not None:
        execution.error_message = error_message
    execution.total_duration_ms = round(duration_ms, 2)
    execution.completed_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(execution)
    return execution
