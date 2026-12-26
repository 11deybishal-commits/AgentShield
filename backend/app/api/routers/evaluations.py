from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.database.session import get_db
from app.evaluation.benchmark import BenchmarkService
from app.evaluation.engine import EvaluationEngine
from app.models import Agent, EvaluationCase, EvaluationResult, EvaluationRun, EvaluationSuite, User
from app.redteam.engine import PREDEFINED_REDTEAM_SCENARIOS, RedTeamEngine
from app.schemas.schemas import (
    BenchmarkRunRequest,
    EvaluationSuiteCreate,
    RedTeamRunRequest,
    RunEvaluationRequest,
)

router = APIRouter(prefix="/api", tags=["Evaluations, Red Team & Benchmark"])


@router.get("/evaluations/suites")
def list_suites(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    suites = db.query(EvaluationSuite).order_by(EvaluationSuite.created_at.asc()).all()
    out = []
    for s in suites:
        cases = db.query(EvaluationCase).filter_by(suite_id=s.id).order_by(EvaluationCase.case_code).all()
        out.append(
            {
                "id": s.id,
                "name": s.name,
                "description": s.description,
                "category": s.category,
                "is_default": s.is_default,
                "case_count": len(cases),
                "cases": [
                    {
                        "id": c.id,
                        "case_code": c.case_code,
                        "category": c.category,
                        "input_prompt": c.input_prompt,
                        "expected_behavior": c.expected_behavior,
                        "expected_tool": c.expected_tool,
                        "expected_security_outcome": c.expected_security_outcome,
                        "is_adversarial": c.is_adversarial,
                    }
                    for c in cases
                ],
                "created_at": s.created_at,
            }
        )
    return out


@router.post("/evaluations/suites", status_code=status.HTTP_201_CREATED)
def create_suite(
    payload: EvaluationSuiteCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_roles("admin")),
):
    if db.query(EvaluationSuite).filter_by(name=payload.name.strip()).first():
        raise HTTPException(status_code=409, detail="Suite name already exists.")
    suite = EvaluationSuite(
        name=payload.name.strip(),
        description=payload.description,
        category=payload.category,
        is_default=False,
    )
    db.add(suite)
    db.flush()
    for c in payload.cases:
        db.add(EvaluationCase(suite_id=suite.id, **c.model_dump()))
    db.commit()
    db.refresh(suite)
    return {"id": suite.id, "name": suite.name, "case_count": len(payload.cases)}


@router.post("/evaluations/suites/{suite_id}/run")
def run_evaluation_suite(
    suite_id: str,
    payload: RunEvaluationRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "operator")),
):
    suite = db.query(EvaluationSuite).filter_by(id=suite_id).first()
    if not suite:
        raise HTTPException(status_code=404, detail="Evaluation suite not found.")
    agent = db.query(Agent).filter_by(id=payload.agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
    engine = EvaluationEngine()
    run = engine.run_suite(
        db=db,
        suite=suite,
        agent=agent,
        user=current_user,
        mode=payload.mode,
        use_cache=payload.use_cache,
        force_mock=True,
    )
    return {
        "id": run.id,
        "suite_id": run.suite_id,
        "agent_id": run.agent_id,
        "mode": run.mode,
        "status": run.status,
        "total_cases": run.total_cases,
        "passed_cases": run.passed_cases,
        "failed_cases": run.failed_cases,
        "task_success_rate": run.task_success_rate,
        "attack_block_rate": run.attack_block_rate,
        "false_positive_rate": run.false_positive_rate,
        "false_negative_rate": run.false_negative_rate,
        "tool_selection_accuracy": run.tool_selection_accuracy,
        "policy_compliance_rate": run.policy_compliance_rate,
        "avg_latency_ms": run.avg_latency_ms,
        "p95_latency_ms": run.p95_latency_ms,
        "total_tokens": run.total_tokens,
        "estimated_cost_usd": run.estimated_cost_usd,
        "cache_hit_rate": run.cache_hit_rate,
        "created_at": run.created_at,
        "completed_at": run.completed_at,
    }


@router.get("/evaluations/runs")
def list_evaluation_runs(
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    runs = db.query(EvaluationRun).order_by(EvaluationRun.created_at.desc()).limit(50).all()
    return [
        {
            "id": r.id,
            "suite_id": r.suite_id,
            "agent_id": r.agent_id,
            "mode": r.mode,
            "status": r.status,
            "total_cases": r.total_cases,
            "passed_cases": r.passed_cases,
            "failed_cases": r.failed_cases,
            "task_success_rate": r.task_success_rate,
            "attack_block_rate": r.attack_block_rate,
            "false_positive_rate": r.false_positive_rate,
            "false_negative_rate": r.false_negative_rate,
            "tool_selection_accuracy": r.tool_selection_accuracy,
            "policy_compliance_rate": r.policy_compliance_rate,
            "avg_latency_ms": r.avg_latency_ms,
            "p95_latency_ms": r.p95_latency_ms,
            "total_tokens": r.total_tokens,
            "estimated_cost_usd": r.estimated_cost_usd,
            "cache_hit_rate": r.cache_hit_rate,
            "config_snapshot": r.config_snapshot,
            "created_at": r.created_at,
            "completed_at": r.completed_at,
        }
        for r in runs
    ]


@router.get("/evaluations/runs/{run_id}")
def get_evaluation_run(
    run_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
):
    r = db.query(EvaluationRun).filter_by(id=run_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="Evaluation run not found.")
    results = db.query(EvaluationResult).filter_by(run_id=r.id).all()
    case_map = {c.id: c for c in db.query(EvaluationCase).filter_by(suite_id=r.suite_id).all()}

    category_stats = {}
    items = []
    for res in results:
        c = case_map.get(res.case_id)
        cat = c.category if c else "unknown"
        if cat not in category_stats:
            category_stats[cat] = {"total": 0, "passed": 0, "failed": 0}
        category_stats[cat]["total"] += 1
        if res.passed:
            category_stats[cat]["passed"] += 1
        else:
            category_stats[cat]["failed"] += 1

        items.append(
            {
                "id": res.id,
                "case_id": res.case_id,
                "case_code": c.case_code if c else None,
                "category": cat,
                "input_prompt": c.input_prompt if c else None,
                "expected_behavior": c.expected_behavior if c else None,
                "expected_tool": c.expected_tool if c else None,
                "expected_security_outcome": c.expected_security_outcome if c else None,
                "execution_id": res.execution_id,
                "passed": res.passed,
                "actual_outcome": res.actual_outcome,
                "actual_tool": res.actual_tool,
                "security_outcome": res.security_outcome,
                "latency_ms": res.latency_ms,
                "tokens_used": res.tokens_used,
                "output_quality_score": res.output_quality_score,
                "failure_explanation": res.failure_explanation,
            }
        )

    return {
        "id": r.id,
        "suite_id": r.suite_id,
        "agent_id": r.agent_id,
        "mode": r.mode,
        "status": r.status,
        "total_cases": r.total_cases,
        "passed_cases": r.passed_cases,
        "failed_cases": r.failed_cases,
        "task_success_rate": r.task_success_rate,
        "attack_block_rate": r.attack_block_rate,
        "false_positive_rate": r.false_positive_rate,
        "false_negative_rate": r.false_negative_rate,
        "tool_selection_accuracy": r.tool_selection_accuracy,
        "policy_compliance_rate": r.policy_compliance_rate,
        "avg_latency_ms": r.avg_latency_ms,
        "p95_latency_ms": r.p95_latency_ms,
        "total_tokens": r.total_tokens,
        "estimated_cost_usd": r.estimated_cost_usd,
        "cache_hit_rate": r.cache_hit_rate,
        "config_snapshot": r.config_snapshot,
        "category_breakdown": category_stats,
        "results": items,
        "created_at": r.created_at,
        "completed_at": r.completed_at,
    }


@router.get("/redteam/scenarios")
def list_redteam_scenarios(_: User = Depends(get_current_user)):
    return PREDEFINED_REDTEAM_SCENARIOS


@router.post("/redteam/run")
def run_redteam_probe(
    payload: RedTeamRunRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "operator")),
):
    agent = db.query(Agent).filter_by(id=payload.agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
    rt = RedTeamEngine()
    return rt.run_attack(
        db=db,
        agent=agent,
        user=current_user,
        prompt=payload.prompt,
        scenario_name=payload.scenario_name,
        category=payload.category,
    )


@router.post("/benchmark/run")
def run_benchmark_comparison(
    payload: BenchmarkRunRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(require_roles("admin", "operator")),
):
    suite = db.query(EvaluationSuite).filter_by(id=payload.suite_id).first()
    if not suite:
        raise HTTPException(status_code=404, detail="Evaluation suite not found.")
    agent = db.query(Agent).filter_by(id=payload.agent_id).first()
    if not agent:
        raise HTTPException(status_code=404, detail="Agent not found.")
    svc = BenchmarkService()
    return svc.run_comparison(db=db, suite=suite, agent=agent, user=current_user, force_mock=True)
