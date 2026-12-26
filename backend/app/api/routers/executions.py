import json
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.agents.runtime import AgentRuntime
from app.api.deps import enforce_rate_limit, get_current_user, require_roles
from app.database.session import get_db
from app.models import Agent, Execution, TraceEvent, User
from app.schemas.schemas import (
    ExecuteAgentRequest,
    ExecutionDetailOut,
    ExecutionOut,
    TraceEventOut,
)

router = APIRouter(prefix="/api", tags=["Executions"])


@router.post("/agents/{agent_id}/execute", response_model=ExecutionDetailOut)
def execute_agent(
    agent_id: str,
    payload: ExecuteAgentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "operator")),
    _rl: User = Depends(enforce_rate_limit),
):
    agent = db.query(Agent).filter_by(id=agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")

    runtime = AgentRuntime()
    execution = runtime.run(
        db=db,
        agent=agent,
        user=current_user,
        prompt=payload.prompt,
        mode="protected",
        use_cache=payload.use_cache,
        idempotency_key=payload.idempotency_key,
    )
    traces = (
        db.query(TraceEvent)
        .filter_by(execution_id=execution.id)
        .order_by(TraceEvent.sequence_number)
        .all()
    )
    out = ExecutionDetailOut.model_validate(execution)
    out.trace_events = [TraceEventOut.model_validate(t) for t in traces]
    return out


@router.post("/agents/{agent_id}/execute/stream")
def execute_agent_stream(
    agent_id: str,
    payload: ExecuteAgentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "operator")),
    _rl: User = Depends(enforce_rate_limit),
):
    """SSE endpoint returning authoritative gateway-verified trace events and final execution."""
    agent = db.query(Agent).filter_by(id=agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")

    runtime = AgentRuntime()
    execution = runtime.run(
        db=db,
        agent=agent,
        user=current_user,
        prompt=payload.prompt,
        mode="protected",
        use_cache=payload.use_cache,
        idempotency_key=payload.idempotency_key,
    )
    traces = (
        db.query(TraceEvent)
        .filter_by(execution_id=execution.id)
        .order_by(TraceEvent.sequence_number)
        .all()
    )

    def event_stream():
        for tr in traces:
            ev_payload = {
                "type": "trace",
                "data": TraceEventOut.model_validate(tr).model_dump(mode="json"),
            }
            yield f"data: {json.dumps(ev_payload)}\n\n"
        final_payload = {
            "type": "final",
            "data": ExecutionDetailOut(
                **ExecutionOut.model_validate(execution).model_dump(),
                trace_events=[TraceEventOut.model_validate(t) for t in traces],
            ).model_dump(mode="json"),
        }
        yield f"data: {json.dumps(final_payload)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/executions", response_model=List[ExecutionOut])
def list_executions(
    agent_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    q = db.query(Execution)
    if agent_id:
        q = q.filter(Execution.agent_id == agent_id)
    if status:
        q = q.filter(Execution.status == status.upper())
    return q.order_by(Execution.created_at.desc()).offset(offset).limit(limit).all()


@router.get("/executions/{execution_id}", response_model=ExecutionDetailOut)
def get_execution(
    execution_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    execution = db.query(Execution).filter_by(id=execution_id).first()
    if not execution:
        raise HTTPException(status_code=404, detail="Execution not found.")
    traces = (
        db.query(TraceEvent)
        .filter_by(execution_id=execution.id)
        .order_by(TraceEvent.sequence_number)
        .all()
    )
    out = ExecutionDetailOut.model_validate(execution)
    out.trace_events = [TraceEventOut.model_validate(t) for t in traces]
    return out
