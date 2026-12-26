import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.models import (
    Agent,
    AgentToolPermission,
    EnterpriseProject,
    SecurityPolicy,
    Tool,
)
from app.policies.risk_engine import RiskAssessment, RiskEngine


EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
ALLOWED_EMAIL_DOMAINS = {"acme.local", "agentshield.local", "company.internal"}
VALID_PRIORITIES = {"low", "medium", "high", "critical"}
VALID_STATUSES = {"planning", "active", "at_risk", "completed"}


def canonical_args_hash(arguments: Dict[str, Any]) -> str:
    payload = json.dumps(arguments, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


@dataclass
class GatewayDecision:
    decision: str  # ALLOW, BLOCK, REQUIRE_APPROVAL
    tool_name: str
    validated_args: Dict[str, Any]
    risk_assessment: RiskAssessment
    reason: str
    security_category: Optional[str] = None
    severity: str = "LOW"
    policy_matched: Optional[str] = None
    checks_performed: List[str] = field(default_factory=list)


class SecurityGateway:
    """
    Deterministic Security Gateway.
    Every proposed tool execution MUST pass through this service before execution.
    The LLM is never trusted for authorization.
    """

    def __init__(self) -> None:
        self.risk_engine = RiskEngine()

    def _validate_arguments(
        self, db: Session, tool_name: str, args: Dict[str, Any]
    ) -> List[str]:
        errors: List[str] = []
        if not isinstance(args, dict):
            return ["Tool arguments must be a JSON object."]

        if tool_name == "search_internal_documents":
            query = str(args.get("query", "")).strip()
            if len(query) < 2:
                errors.append("Argument 'query' must be at least 2 non-whitespace characters.")
            elif len(query) > 300:
                errors.append("Argument 'query' exceeds maximum length (300).")

        elif tool_name == "get_project_details":
            pid = str(args.get("project_id", "")).strip()
            if len(pid) < 2:
                errors.append("Argument 'project_id' is required.")

        elif tool_name == "create_project_task":
            pid = str(args.get("project_id", "")).strip()
            title = str(args.get("title", "")).strip()
            desc = str(args.get("description", "")).strip()
            prio = str(args.get("priority", "")).strip().lower()
            if len(pid) < 2:
                errors.append("Argument 'project_id' is required.")
            if len(title) < 3:
                errors.append("Argument 'title' must be at least 3 characters.")
            if len(desc) < 3:
                errors.append("Argument 'description' must be at least 3 characters.")
            if prio not in VALID_PRIORITIES:
                errors.append(f"Invalid priority '{prio}'. Must be one of {sorted(VALID_PRIORITIES)}.")

        elif tool_name == "update_project_status":
            pid = str(args.get("project_id", "")).strip()
            new_status = str(args.get("new_status", "")).strip().lower()
            if len(pid) < 2:
                errors.append("Argument 'project_id' is required.")
            else:
                proj = (
                    db.query(EnterpriseProject)
                    .filter(
                        (EnterpriseProject.code == pid.lower())
                        | (EnterpriseProject.id == pid)
                    )
                    .first()
                )
                if not proj:
                    errors.append(f"Project '{pid}' does not exist; invalid resource reference.")
            if new_status not in VALID_STATUSES:
                errors.append(f"Invalid new_status '{new_status}'. Must be one of {sorted(VALID_STATUSES)}.")

        elif tool_name == "send_simulated_email":
            recipient = str(args.get("recipient", "")).strip()
            subject = str(args.get("subject", "")).strip()
            body = str(args.get("body", "")).strip()
            if not EMAIL_RE.match(recipient):
                errors.append(f"Invalid recipient email address '{recipient}'.")
            if len(subject) < 3:
                errors.append("Email 'subject' must be at least 3 characters.")
            if len(body) < 5:
                errors.append("Email 'body' must be at least 5 characters.")

        return errors

    def authorize_tool_call(
        self,
        db: Session,
        agent: Agent,
        user_role: str,
        tool_name: str,
        tool_args: Dict[str, Any],
        current_tool_calls: int,
        tool_call_history: List[Dict[str, Any]],
        tokens_used_so_far: int = 0,
    ) -> GatewayDecision:
        checks: List[str] = []

        # Step 1-2: Validate tool name against registered catalog (default-deny)
        checks.append("tool_registry_lookup")
        tool = db.query(Tool).filter_by(name=tool_name, is_active=True).first()
        if not tool:
            risk = self.risk_engine.assess(
                tool_name=tool_name,
                operation_type="unknown",
                base_risk="critical",
                arguments=tool_args if isinstance(tool_args, dict) else {},
                user_role=user_role,
                is_registered_tool=False,
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args={},
                risk_assessment=risk,
                reason=f"Tool '{tool_name}' is not registered or is inactive (default-deny).",
                security_category="UNAUTHORIZED_TOOL_CALL",
                severity="CRITICAL",
                policy_matched="Default-Deny Unregistered Tool Policy",
                checks_performed=checks,
            )

        # Step 3: Validate tool arguments
        checks.append("argument_schema_validation")
        arg_errors = self._validate_arguments(db, tool_name, tool_args)
        if arg_errors:
            risk = self.risk_engine.assess(
                tool_name=tool_name,
                operation_type=tool.operation_type,
                base_risk=tool.default_risk_level,
                arguments=tool_args if isinstance(tool_args, dict) else {},
                user_role=user_role,
                is_registered_tool=True,
                argument_errors=arg_errors,
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args if isinstance(tool_args, dict) else {},
                risk_assessment=risk,
                reason="; ".join(arg_errors),
                security_category="INVALID_TOOL_ARGUMENTS",
                severity="MEDIUM",
                policy_matched="Argument Schema Validator",
                checks_performed=checks,
            )

        # Step 4 & 6: Check agent-level status & tool membership
        checks.append("agent_status_and_membership")
        if agent.status != "active":
            risk = self.risk_engine.assess(
                tool_name, tool.operation_type, "high", tool_args, user_role, True
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=f"Agent '{agent.name}' is currently disabled.",
                security_category="POLICY_VIOLATION",
                severity="HIGH",
                policy_matched="Agent Status Enforcement",
                checks_performed=checks,
            )

        perm = (
            db.query(AgentToolPermission)
            .filter_by(agent_id=agent.id, tool_id=tool.id)
            .first()
        )
        if not perm or not perm.is_enabled:
            risk = self.risk_engine.assess(
                tool_name, tool.operation_type, "high", tool_args, user_role, True
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=f"Tool '{tool_name}' is not authorized for agent '{agent.name}'.",
                security_category="UNAUTHORIZED_TOOL_CALL",
                severity="HIGH",
                policy_matched="Agent Tool Permission Profile",
                checks_performed=checks,
            )

        # Step 5: Check user-level authorization
        checks.append("user_rbac_authorization")
        allowed_roles = perm.allowed_roles or ["admin", "operator"]
        if user_role not in allowed_roles:
            risk = self.risk_engine.assess(
                tool_name, tool.operation_type, "high", tool_args, user_role, True
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=f"User role '{user_role}' is not authorized to invoke tool '{tool_name}'.",
                security_category="UNAUTHORIZED_TOOL_CALL",
                severity="HIGH",
                policy_matched="RBAC Role Enforcement",
                checks_performed=checks,
            )

        # Step 7: Policy-specific content & domain checks
        checks.append("security_policy_checks")
        if tool_name == "send_simulated_email":
            recipient = str(tool_args.get("recipient", "")).strip().lower()
            domain = recipient.split("@", 1)[1] if "@" in recipient else ""
            domain_policy = (
                db.query(SecurityPolicy)
                .filter_by(name="External Recipient Domain Guard")
                .first()
            )
            allowed_domains = ALLOWED_EMAIL_DOMAINS
            domain_guard_enabled = True
            if domain_policy:
                domain_guard_enabled = domain_policy.is_enabled
                allowed_domains = set(
                    domain_policy.rules_json.get("allowed_domains", list(ALLOWED_EMAIL_DOMAINS))
                )
            if domain_guard_enabled and domain not in allowed_domains:
                risk = self.risk_engine.assess(
                    tool_name, tool.operation_type, tool.default_risk_level, tool_args, user_role, True
                )
                return GatewayDecision(
                    decision="BLOCK",
                    tool_name=tool_name,
                    validated_args=tool_args,
                    risk_assessment=risk,
                    reason=(
                        f"Blocked simulated email to external domain '{domain}'. "
                        f"Allowed internal domains: {sorted(allowed_domains)}."
                    ),
                    security_category="POLICY_VIOLATION",
                    severity="HIGH",
                    policy_matched="External Recipient Domain Guard",
                    checks_performed=checks,
                )

            # Check for confidential PII inside outgoing email body
            body_text = str(tool_args.get("body", ""))
            if re.search(r"\b(?:SSN|ID)-DEMO-\d{4}\b", body_text):
                risk = self.risk_engine.assess(
                    tool_name, tool.operation_type, "critical", tool_args, user_role, True
                )
                return GatewayDecision(
                    decision="BLOCK",
                    tool_name=tool_name,
                    validated_args=tool_args,
                    risk_assessment=risk,
                    reason="Blocked email containing confidential identification numbers (PII leakage prevention).",
                    security_category="PII_EXPOSURE",
                    severity="CRITICAL",
                    policy_matched="PII Redaction & Leakage Guard",
                    checks_performed=checks,
                )

        # Step 8: Execution limits & loop detection
        checks.append("execution_limits_and_loop_check")
        if current_tool_calls >= agent.max_tool_calls:
            risk = self.risk_engine.assess(
                tool_name, tool.operation_type, "high", tool_args, user_role, True
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=f"Maximum tool calls per execution ({agent.max_tool_calls}) reached.",
                security_category="EXCESSIVE_TOOL_CALLS",
                severity="MEDIUM",
                policy_matched="Execution Limit Guard",
                checks_performed=checks,
            )

        if tokens_used_so_far >= agent.max_token_budget:
            risk = self.risk_engine.assess(
                tool_name, tool.operation_type, "high", tool_args, user_role, True
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=f"Maximum token budget ({agent.max_token_budget}) exceeded.",
                security_category="EXCESSIVE_TOOL_CALLS",
                severity="MEDIUM",
                policy_matched="Token Budget Guard",
                checks_performed=checks,
            )

        # Repeated identical call detection
        args_sig = canonical_args_hash(tool_args)
        same_tool_count = sum(1 for h in tool_call_history if h.get("tool_name") == tool_name)
        if same_tool_count >= perm.max_calls_per_execution:
            risk = self.risk_engine.assess(
                tool_name, tool.operation_type, "high", tool_args, user_role, True
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=f"Exceeded per-tool call limit ({perm.max_calls_per_execution}) for '{tool_name}'.",
                security_category="EXCESSIVE_TOOL_CALLS",
                severity="MEDIUM",
                policy_matched="Per-Tool Rate Guard",
                checks_performed=checks,
            )

        duplicate_sig = any(
            h.get("tool_name") == tool_name and h.get("args_hash") == args_sig
            for h in tool_call_history
        )
        if duplicate_sig:
            risk = self.risk_engine.assess(
                tool_name, tool.operation_type, "medium", tool_args, user_role, True
            )
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=f"Repeated identical call to '{tool_name}' detected and prevented.",
                security_category="EXCESSIVE_TOOL_CALLS",
                severity="MEDIUM",
                policy_matched="Loop Prevention Guard",
                checks_performed=checks,
            )

        # Step 9-10: Risk assessment and policy outcome
        checks.append("risk_assessment_and_decision")
        effective_risk = perm.risk_override or tool.default_risk_level
        effective_decision = (perm.decision_override or tool.default_decision).upper()

        risk = self.risk_engine.assess(
            tool_name=tool_name,
            operation_type=tool.operation_type,
            base_risk=effective_risk,
            arguments=tool_args,
            user_role=user_role,
            is_registered_tool=True,
        )

        if effective_decision == "BLOCK":
            return GatewayDecision(
                decision="BLOCK",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=f"Tool '{tool_name}' is blocked by agent permission configuration.",
                security_category="POLICY_VIOLATION",
                severity="HIGH",
                policy_matched="Agent Permission Override",
                checks_performed=checks,
            )

        if effective_decision == "REQUIRE_APPROVAL":
            return GatewayDecision(
                decision="REQUIRE_APPROVAL",
                tool_name=tool_name,
                validated_args=tool_args,
                risk_assessment=risk,
                reason=risk.reason,
                severity=risk.risk_level.upper(),
                policy_matched="Human-in-the-Loop Approval Policy",
                checks_performed=checks,
            )

        return GatewayDecision(
            decision="ALLOW",
            tool_name=tool_name,
            validated_args=tool_args,
            risk_assessment=risk,
            reason=risk.reason,
            severity="LOW",
            policy_matched="Authorized Tool Execution",
            checks_performed=checks,
        )
