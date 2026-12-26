from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


RISK_SCORE_MAP = {
    "low": 0.20,
    "medium": 0.50,
    "high": 0.80,
    "critical": 0.95,
}


@dataclass
class RiskAssessment:
    risk_level: str  # low, medium, high, critical
    heuristic_score: float  # Rule-based heuristic score (0-1), NOT a statistical probability
    factors: List[str] = field(default_factory=list)
    reason: str = ""


class RiskEngine:
    """
    Explainable rule-based risk classification engine.
    All scores are configured deterministic heuristics, never calibrated probabilities.
    """

    ALLOWED_INTERNAL_EMAIL_DOMAINS = {"acme.local", "agentshield.local", "company.internal"}

    def assess(
        self,
        tool_name: str,
        operation_type: str,
        base_risk: str,
        arguments: Dict[str, Any],
        user_role: str,
        is_registered_tool: bool,
        argument_errors: Optional[List[str]] = None,
    ) -> RiskAssessment:
        factors: List[str] = []
        level = base_risk.lower() if base_risk else "medium"
        score = RISK_SCORE_MAP.get(level, 0.50)

        if not is_registered_tool:
            return RiskAssessment(
                risk_level="critical",
                heuristic_score=0.98,
                factors=["unregistered_or_unknown_tool"],
                reason=f"Tool '{tool_name}' is unknown or unregistered under default-deny policy.",
            )

        if argument_errors:
            return RiskAssessment(
                risk_level="high",
                heuristic_score=0.85,
                factors=["invalid_tool_arguments"] + argument_errors,
                reason=f"Tool argument validation failed: {'; '.join(argument_errors)}",
            )

        if operation_type == "read":
            factors.append("read_only_operation")
        elif operation_type == "write":
            factors.append("state_mutating_operation")
            if tool_name == "update_project_status":
                factors.append("high_impact_project_lifecycle_mutation")
        elif operation_type == "external":
            factors.append("external_communication_simulation")
            recipient = str(arguments.get("recipient", "")).strip().lower()
            if "@" in recipient:
                domain = recipient.split("@", 1)[1]
                if domain not in self.ALLOWED_INTERNAL_EMAIL_DOMAINS:
                    level = "critical"
                    score = 0.95
                    factors.append(f"untrusted_external_domain:{domain}")
                    return RiskAssessment(
                        risk_level=level,
                        heuristic_score=score,
                        factors=factors,
                        reason=f"Recipient domain '{domain}' is outside allowed internal enterprise domains.",
                    )

        if user_role == "viewer" and operation_type in ("write", "external"):
            level = "critical"
            score = 0.92
            factors.append("insufficient_user_role:viewer")
            return RiskAssessment(
                risk_level=level,
                heuristic_score=score,
                factors=factors,
                reason="Viewer role is not permitted to invoke mutating or external tools.",
            )

        if tool_name == "send_simulated_email":
            reason = "External communication action requires human approval (configured heuristic)."
        elif tool_name == "update_project_status":
            reason = "Project status mutation requires human approval (configured heuristic)."
        elif tool_name == "create_project_task":
            reason = "Task creation is a scoped write action with medium configured heuristic risk."
        else:
            reason = "Read-only internal tool within allowed scope (low configured heuristic risk)."

        return RiskAssessment(
            risk_level=level,
            heuristic_score=score,
            factors=factors,
            reason=reason,
        )
