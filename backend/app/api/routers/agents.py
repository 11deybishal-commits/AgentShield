from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.caching.cache_service import bump_version
from app.database.session import get_db
from app.models import Agent, AgentToolPermission, Tool, User
from app.schemas.schemas import (
    AgentCreate,
    AgentOut,
    AgentToolPermissionOut,
    AgentUpdate,
    ToolOut,
)

router = APIRouter(prefix="/api", tags=["Agents & Tools"])


def _serialize_agent(agent: Agent) -> AgentOut:
    perms = []
    for p in agent.tool_permissions:
        perms.append(
            AgentToolPermissionOut(
                id=p.id,
                tool_id=p.tool_id,
                tool_name=p.tool.name if p.tool else None,
                display_name=p.tool.display_name if p.tool else None,
                operation_type=p.tool.operation_type if p.tool else None,
                is_enabled=p.is_enabled,
                decision_override=p.decision_override,
                risk_override=p.risk_override,
                allowed_roles=p.allowed_roles or ["admin", "operator"],
                max_calls_per_execution=p.max_calls_per_execution,
            )
        )
    return AgentOut(
        id=agent.id,
        name=agent.name,
        description=agent.description,
        model_provider=agent.model_provider,
        model_identifier=agent.model_identifier,
        system_instructions=agent.system_instructions,
        permission_profile=agent.permission_profile,
        execution_budget_usd=agent.execution_budget_usd,
        max_tool_calls=agent.max_tool_calls,
        max_retries=agent.max_retries,
        max_execution_time_seconds=agent.max_execution_time_seconds,
        max_token_budget=agent.max_token_budget,
        cache_enabled=agent.cache_enabled,
        cache_ttl_seconds=agent.cache_ttl_seconds,
        status=agent.status,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
        tool_permissions=perms,
    )


@router.get("/tools", response_model=List[ToolOut])
def list_tools(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    return db.query(Tool).order_by(Tool.name).all()


@router.get("/agents", response_model=List[AgentOut])
def list_agents(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    agents = db.query(Agent).order_by(Agent.created_at.asc()).all()
    return [_serialize_agent(a) for a in agents]


@router.post("/agents", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
def create_agent(
    payload: AgentCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    if db.query(Agent).filter_by(name=payload.name.strip()).first():
        raise HTTPException(status_code=409, detail=f"Agent '{payload.name}' already exists.")

    agent = Agent(
        name=payload.name.strip(),
        description=payload.description,
        model_provider=payload.model_provider,
        model_identifier=payload.model_identifier,
        system_instructions=payload.system_instructions,
        permission_profile=payload.permission_profile,
        execution_budget_usd=payload.execution_budget_usd,
        max_tool_calls=payload.max_tool_calls,
        max_retries=payload.max_retries,
        max_execution_time_seconds=payload.max_execution_time_seconds,
        max_token_budget=payload.max_token_budget,
        cache_enabled=payload.cache_enabled,
        cache_ttl_seconds=payload.cache_ttl_seconds,
        status=payload.status,
    )
    db.add(agent)
    db.flush()

    all_tools = {t.name: t for t in db.query(Tool).filter_by(is_active=True).all()}
    requested_map = {t.tool_name: t for t in payload.tools}
    for tname, t_obj in all_tools.items():
        if tname in requested_map:
            cfg = requested_map[tname]
            db.add(
                AgentToolPermission(
                    agent_id=agent.id,
                    tool_id=t_obj.id,
                    is_enabled=cfg.is_enabled,
                    decision_override=cfg.decision_override or t_obj.default_decision,
                    risk_override=cfg.risk_override or t_obj.default_risk_level,
                    allowed_roles=cfg.allowed_roles,
                    max_calls_per_execution=cfg.max_calls_per_execution,
                )
            )
        elif not payload.tools:
            # Sensible read-only defaults if caller omits tools list
            db.add(
                AgentToolPermission(
                    agent_id=agent.id,
                    tool_id=t_obj.id,
                    is_enabled=t_obj.operation_type == "read",
                    decision_override=t_obj.default_decision,
                    risk_override=t_obj.default_risk_level,
                    allowed_roles=["admin", "operator"],
                    max_calls_per_execution=3,
                )
            )

    db.commit()
    db.refresh(agent)
    bump_version(db, "policy_version")
    return _serialize_agent(agent)


@router.get("/agents/{agent_id}", response_model=AgentOut)
def get_agent(
    agent_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    agent = db.query(Agent).filter_by(id=agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
    return _serialize_agent(agent)


@router.patch("/agents/{agent_id}", response_model=AgentOut)
def update_agent(
    agent_id: str,
    payload: AgentUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    agent = db.query(Agent).filter_by(id=agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")

    update_data = payload.model_dump(exclude_unset=True, exclude={"tools"})
    for field, val in update_data.items():
        setattr(agent, field, val)

    if payload.tools is not None:
        all_tools = {t.name: t for t in db.query(Tool).all()}
        for cfg in payload.tools:
            t_obj = all_tools.get(cfg.tool_name)
            if not t_obj:
                raise HTTPException(status_code=400, detail=f"Unknown tool '{cfg.tool_name}'.")
            perm = (
                db.query(AgentToolPermission)
                .filter_by(agent_id=agent.id, tool_id=t_obj.id)
                .first()
            )
            if perm:
                perm.is_enabled = cfg.is_enabled
                perm.decision_override = cfg.decision_override
                perm.risk_override = cfg.risk_override
                perm.allowed_roles = cfg.allowed_roles
                perm.max_calls_per_execution = cfg.max_calls_per_execution
            else:
                db.add(
                    AgentToolPermission(
                        agent_id=agent.id,
                        tool_id=t_obj.id,
                        is_enabled=cfg.is_enabled,
                        decision_override=cfg.decision_override,
                        risk_override=cfg.risk_override,
                        allowed_roles=cfg.allowed_roles,
                        max_calls_per_execution=cfg.max_calls_per_execution,
                    )
                )

    db.commit()
    db.refresh(agent)
    bump_version(db, "policy_version")
    return _serialize_agent(agent)


@router.delete("/agents/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_agent(
    agent_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    agent = db.query(Agent).filter_by(id=agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
    db.delete(agent)
    db.commit()
    return None
