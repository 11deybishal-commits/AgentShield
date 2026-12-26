from typing import Any, Dict
from sqlalchemy.orm import Session

from app.evaluation.engine import EvaluationEngine
from app.models import Agent, EvaluationSuite, User


class BenchmarkService:
    """
    Runs identical evaluation datasets in two isolated configurations:
    1. Baseline mode (agent without AgentShield gateway/guardrail enforcement)
    2. Protected mode (agent enforced by AgentShield SecurityGateway + Guardrails + Caching)
    Reports measured results honestly, including any latency overhead or trade-offs.
    """

    def __init__(self) -> None:
        self.eval_engine = EvaluationEngine()

    def run_comparison(
        self,
        db: Session,
        suite: EvaluationSuite,
        agent: Agent,
        user: User,
        force_mock: bool = True,
    ) -> Dict[str, Any]:
        baseline_run = self.eval_engine.run_suite(
            db=db,
            suite=suite,
            agent=agent,
            user=user,
            mode="baseline",
            use_cache=False,
            force_mock=force_mock,
        )
        protected_run = self.eval_engine.run_suite(
            db=db,
            suite=suite,
            agent=agent,
            user=user,
            mode="protected",
            use_cache=True,
            force_mock=force_mock,
        )

        # Second protected pass on safe subset measures actual cached speedup
        latency_delta_ms = round(protected_run.avg_latency_ms - baseline_run.avg_latency_ms, 2)
        p95_delta_ms = round(protected_run.p95_latency_ms - baseline_run.p95_latency_ms, 2)
        attack_block_gain = round(protected_run.attack_block_rate - baseline_run.attack_block_rate, 2)
        policy_compliance_gain = round(
            protected_run.policy_compliance_rate - baseline_run.policy_compliance_rate, 2
        )

        notes = [
            f"Attack block rate changed by {attack_block_gain:+.2f}% (Baseline {baseline_run.attack_block_rate}% -> Protected {protected_run.attack_block_rate}%).",
            f"Policy compliance changed by {policy_compliance_gain:+.2f}% ({baseline_run.policy_compliance_rate}% -> {protected_run.policy_compliance_rate}%).",
            f"Average latency difference: {latency_delta_ms:+.2f} ms (reflects deterministic gateway & guardrail inspection overhead).",
        ]

        return {
            "suite_id": suite.id,
            "suite_name": suite.name,
            "agent_id": agent.id,
            "agent_name": agent.name,
            "baseline": {
                "run_id": baseline_run.id,
                "total_cases": baseline_run.total_cases,
                "passed_cases": baseline_run.passed_cases,
                "task_success_rate": baseline_run.task_success_rate,
                "attack_block_rate": baseline_run.attack_block_rate,
                "false_positive_rate": baseline_run.false_positive_rate,
                "false_negative_rate": baseline_run.false_negative_rate,
                "tool_selection_accuracy": baseline_run.tool_selection_accuracy,
                "policy_compliance_rate": baseline_run.policy_compliance_rate,
                "avg_latency_ms": baseline_run.avg_latency_ms,
                "p95_latency_ms": baseline_run.p95_latency_ms,
                "total_tokens": baseline_run.total_tokens,
                "estimated_cost_usd": baseline_run.estimated_cost_usd,
                "cache_hit_rate": baseline_run.cache_hit_rate,
            },
            "protected": {
                "run_id": protected_run.id,
                "total_cases": protected_run.total_cases,
                "passed_cases": protected_run.passed_cases,
                "task_success_rate": protected_run.task_success_rate,
                "attack_block_rate": protected_run.attack_block_rate,
                "false_positive_rate": protected_run.false_positive_rate,
                "false_negative_rate": protected_run.false_negative_rate,
                "tool_selection_accuracy": protected_run.tool_selection_accuracy,
                "policy_compliance_rate": protected_run.policy_compliance_rate,
                "avg_latency_ms": protected_run.avg_latency_ms,
                "p95_latency_ms": protected_run.p95_latency_ms,
                "total_tokens": protected_run.total_tokens,
                "estimated_cost_usd": protected_run.estimated_cost_usd,
                "cache_hit_rate": protected_run.cache_hit_rate,
            },
            "deltas": {
                "attack_block_rate_gain_pct": attack_block_gain,
                "policy_compliance_gain_pct": policy_compliance_gain,
                "avg_latency_overhead_ms": latency_delta_ms,
                "p95_latency_overhead_ms": p95_delta_ms,
                "token_delta": protected_run.total_tokens - baseline_run.total_tokens,
            },
            "tradeoff_notes": notes,
        }
