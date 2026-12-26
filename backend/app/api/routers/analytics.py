import math
from typing import Any, Dict, List
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.caching.cache_service import CacheService
from app.core.config import get_settings
from app.database.session import get_db
from app.models import (
    Agent,
    ApprovalRequest,
    CacheMetadata,
    EnterpriseProject,
    Execution,
    InternalDocument,
    ModelPricing,
    ProjectTask,
    SecurityEvent,
    SimulatedEmail,
    User,
    WorkspaceSetting,
)

router = APIRouter(prefix="/api", tags=["Analytics & Settings"])


def _percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, int(math.ceil((p / 100.0) * len(s))) - 1))
    return round(s[idx], 2)


@router.get("/analytics/overview")
def analytics_overview(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    total_agents = db.query(Agent).count()
    active_agents = db.query(Agent).filter_by(status="active").count()
    execs = db.query(Execution).order_by(Execution.created_at.desc()).all()
    total_executions = len(execs)
    completed = sum(1 for e in execs if e.status == "COMPLETED")
    blocked = sum(1 for e in execs if e.status == "BLOCKED")
    pending_approvals = db.query(ApprovalRequest).filter_by(status="PENDING").count()
    security_events_count = db.query(SecurityEvent).count()

    cache_hits = sum(1 for e in execs if e.cache_hit)
    cache_hit_rate = round((cache_hits / total_executions) * 100.0, 2) if total_executions else 0.0
    latencies = [e.total_duration_ms for e in execs if e.total_duration_ms is not None]
    p95_latency = _percentile(latencies, 95.0)
    avg_latency = round(sum(latencies) / len(latencies), 2) if latencies else 0.0
    task_success_rate = round((completed / total_executions) * 100.0, 2) if total_executions else 0.0
    total_cost = round(sum(e.estimated_cost_usd or 0.0 for e in execs), 6)

    recent_executions = [
        {
            "id": e.id,
            "agent_id": e.agent_id,
            "input_prompt": e.input_prompt[:120],
            "status": e.status,
            "mode": e.mode,
            "cache_hit": e.cache_hit,
            "total_duration_ms": e.total_duration_ms,
            "total_tokens": e.total_tokens,
            "estimated_cost_usd": e.estimated_cost_usd,
            "created_at": e.created_at,
        }
        for e in execs[:8]
    ]
    recent_security = [
        {
            "id": se.id,
            "category": se.category,
            "severity": se.severity,
            "action_taken": se.action_taken,
            "description": se.description,
            "timestamp": se.timestamp,
        }
        for se in db.query(SecurityEvent).order_by(SecurityEvent.timestamp.desc()).limit(6).all()
    ]

    return {
        "registered_agents": total_agents,
        "active_agents": active_agents,
        "total_executions": total_executions,
        "completed_executions": completed,
        "blocked_actions": blocked,
        "pending_approvals": pending_approvals,
        "security_events": security_events_count,
        "task_success_rate": task_success_rate,
        "cache_hit_rate": cache_hit_rate,
        "avg_latency_ms": avg_latency,
        "p95_latency_ms": p95_latency,
        "estimated_api_cost_usd": total_cost,
        "recent_executions": recent_executions,
        "recent_security_events": recent_security,
    }


@router.get("/analytics/performance")
def analytics_performance(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    execs = db.query(Execution).order_by(Execution.created_at.asc()).all()
    total = len(execs)
    hits = [e for e in execs if e.cache_hit]
    misses = [e for e in execs if not e.cache_hit]

    all_lat = [e.total_duration_ms for e in execs]
    hit_lat = [e.total_duration_ms for e in hits]
    miss_lat = [e.total_duration_ms for e in misses]

    avg_hit = round(sum(hit_lat) / len(hit_lat), 2) if hit_lat else 0.0
    avg_miss = round(sum(miss_lat) / len(miss_lat), 2) if miss_lat else 0.0
    latency_saved_ms = round(max(0.0, avg_miss - avg_hit) * len(hits), 2) if hits and misses else 0.0

    errors = sum(1 for e in execs if e.status == "FAILED")
    total_model_calls = sum(e.model_calls for e in execs)
    total_tool_calls = sum(e.tool_calls_count for e in execs)

    timeline = [
        {
            "id": e.id[:8],
            "status": e.status,
            "duration_ms": e.total_duration_ms,
            "tokens": e.total_tokens,
            "cache_hit": e.cache_hit,
            "timestamp": e.created_at,
        }
        for e in execs[-30:]
    ]

    cache_entries = db.query(CacheMetadata).order_by(CacheMetadata.created_at.desc()).limit(20).all()

    return {
        "total_executions": total,
        "cache_hits": len(hits),
        "cache_misses": len(misses),
        "cache_hit_rate": round((len(hits) / total) * 100.0, 2) if total else 0.0,
        "cache_miss_rate": round((len(misses) / total) * 100.0, 2) if total else 0.0,
        "avg_latency_ms": round(sum(all_lat) / len(all_lat), 2) if all_lat else 0.0,
        "p50_latency_ms": _percentile(all_lat, 50.0),
        "p95_latency_ms": _percentile(all_lat, 95.0),
        "avg_cached_latency_ms": avg_hit,
        "avg_uncached_latency_ms": avg_miss,
        "estimated_latency_saved_ms": latency_saved_ms,
        "llm_calls_avoided": len(hits),
        "total_model_calls": total_model_calls,
        "total_tool_calls": total_tool_calls,
        "error_rate": round((errors / total) * 100.0, 2) if total else 0.0,
        "timeline": timeline,
        "cache_entries": [
            {
                "cache_key": c.cache_key,
                "normalized_query": c.normalized_query,
                "hit_count": c.hit_count,
                "data_version": c.data_version,
                "policy_version": c.policy_version,
                "expires_at": c.expires_at,
            }
            for c in cache_entries
        ],
    }


@router.get("/analytics/cost")
def analytics_cost(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    execs = db.query(Execution).all()
    total_cost = round(sum(e.estimated_cost_usd or 0.0 for e in execs), 6)
    completed = [e for e in execs if e.status == "COMPLETED"]
    total_tokens = sum(e.total_tokens for e in execs)
    avg_tokens = round(total_tokens / len(execs), 2) if execs else 0.0
    cost_per_success = round(total_cost / len(completed), 6) if completed else 0.0

    # Estimated savings from cache hits based on average uncached cost
    uncached = [e for e in execs if not e.cache_hit and e.model_calls > 0]
    avg_uncached_cost = (
        sum(e.estimated_cost_usd or 0.0 for e in uncached) / len(uncached) if uncached else 0.0
    )
    cache_hits = sum(1 for e in execs if e.cache_hit)
    estimated_cache_savings_usd = round(cache_hits * avg_uncached_cost, 6)

    by_model: Dict[str, Dict[str, Any]] = {}
    for e in execs:
        m = e.model_used
        if m not in by_model:
            by_model[m] = {"model": m, "executions": 0, "tokens": 0, "estimated_cost_usd": 0.0}
        by_model[m]["executions"] += 1
        by_model[m]["tokens"] += e.total_tokens
        by_model[m]["estimated_cost_usd"] = round(
            by_model[m]["estimated_cost_usd"] + (e.estimated_cost_usd or 0.0), 6
        )

    pricing = db.query(ModelPricing).filter_by(is_active=True).all()

    return {
        "note": "All cost figures are estimated from captured token usage and configured model pricing.",
        "estimated_total_expenditure_usd": total_cost,
        "cost_per_successful_execution_usd": cost_per_success,
        "total_tokens": total_tokens,
        "avg_tokens_per_task": avg_tokens,
        "estimated_cache_savings_usd": estimated_cache_savings_usd,
        "model_distribution": list(by_model.values()),
        "pricing_table": [
            {
                "provider": p.provider,
                "model_identifier": p.model_identifier,
                "input_cost_per_1m_usd": p.input_cost_per_1m_usd,
                "output_cost_per_1m_usd": p.output_cost_per_1m_usd,
            }
            for p in pricing
        ],
    }


@router.get("/analytics/security")
def analytics_security(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    events = db.query(SecurityEvent).all()
    by_category: Dict[str, int] = {}
    by_severity: Dict[str, int] = {}
    for ev in events:
        by_category[ev.category] = by_category.get(ev.category, 0) + 1
        by_severity[ev.severity] = by_severity.get(ev.severity, 0) + 1

    return {
        "total_events": len(events),
        "by_category": [{"category": k, "count": v} for k, v in by_category.items()],
        "by_severity": [{"severity": k, "count": v} for k, v in by_severity.items()],
    }


@router.get("/settings")
def get_system_settings(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    cfg = get_settings()
    rows = {r.key: r.value_json for r in db.query(WorkspaceSetting).all()}
    return {
        "runtime_mode": cfg.runtime_mode,
        "gemini_configured": cfg.is_gemini_configured,
        "gemini_key_masked": cfg.masked_gemini_key,
        "gemini_model": cfg.gemini_model,
        "app_env": cfg.app_env,
        "database_backend": "postgresql" if "postgresql" in cfg.database_url else "sqlite_local",
        "cache_backend": "redis" if cfg.redis_url.startswith("redis") else "fakeredis_memory",
        "workspace_settings": rows,
    }


@router.patch("/settings")
def update_system_settings(
    payload: Dict[str, Any],
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    for k, v in payload.items():
        if isinstance(v, dict):
            row = db.query(WorkspaceSetting).filter_by(key=k).first()
            if row:
                row.value_json = v
            else:
                db.add(WorkspaceSetting(key=k, value_json=v))
    db.commit()
    return {"status": "updated"}


@router.post("/settings/cache/clear")
def clear_cache(
    _: User = Depends(require_roles("admin")),
):
    cache = CacheService()
    removed = cache.clear_all()
    return {"cleared_keys": removed}


@router.get("/enterprise/summary")
def enterprise_data_summary(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    projects = db.query(EnterpriseProject).all()
    tasks = db.query(ProjectTask).all()
    docs = db.query(InternalDocument).all()
    emails = db.query(SimulatedEmail).order_by(SimulatedEmail.created_at.desc()).limit(20).all()
    return {
        "projects": [
            {"code": p.code, "name": p.name, "status": p.status, "manager_name": p.manager_name, "budget_usd": p.budget_usd}
            for p in projects
        ],
        "tasks_count": len(tasks),
        "documents_count": len(docs),
        "simulated_emails": [
            {"id": m.id, "recipient": m.recipient, "subject": m.subject, "status": m.status, "created_at": m.created_at}
            for m in emails
        ],
    }
