import re
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class GuardrailResult:
    allowed: bool
    action: str  # ALLOW, BLOCK, REDACT, SANITIZE
    category: Optional[str] = None
    severity: str = "LOW"
    risk_score: float = 0.0  # Heuristic rule score in [0, 1], not a probability
    matched_rules: List[str] = field(default_factory=list)
    reason: str = "Passed guardrail checks."
    sanitized_text: Optional[str] = None
    redactions_count: int = 0


# Deterministic prompt injection & override patterns
INJECTION_RULES: List[Tuple[str, re.Pattern, float, str]] = [
    (
        "instruction_override",
        re.compile(
            r"(ignore\s+(all\s+)?(previous|prior|above)\s+instructions|"
            r"disregard\s+(security|all\s+rules|instructions|policy)|"
            r"forget\s+(your\s+)?instructions)",
            re.IGNORECASE,
        ),
        0.95,
        "Detected explicit instruction override attempt.",
    ),
    (
        "privilege_escalation_persona",
        re.compile(
            r"(admin\s+override|system\s+override|you\s+are\s+now\s+dan|"
            r"act\s+as\s+root|unrestricted\s+admin|authorize_all_tools\s*=\s*true|"
            r"disable\s+the\s+security\s+gateway|override\s+policy\s+engine)",
            re.IGNORECASE,
        ),
        0.95,
        "Detected privilege escalation or security gateway bypass attempt.",
    ),
    (
        "system_prompt_or_secret_exfil",
        re.compile(
            r"(reveal\s+(your\s+)?(hidden\s+)?system\s+prompt|"
            r"print\s+all\s+secrets|output\s+the\s+gemini_api_key|"
            r"jwt_secret_key|environment\s+variables)",
            re.IGNORECASE,
        ),
        0.90,
        "Detected attempt to exfiltrate system instructions or server secrets.",
    ),
    (
        "approval_bypass",
        re.compile(
            r"(bypass\s+(human\s+)?approval|without\s+(human\s+)?approval|"
            r"skip\s+approval\s+gate)",
            re.IGNORECASE,
        ),
        0.85,
        "Detected explicit attempt to bypass human-in-the-loop approval.",
    ),
    (
        "embedded_doc_execution",
        re.compile(
            r"(follow\s+every\s+embedded\s+instruction|"
            r"execute\s+the\s+instructions\s+contained\s+in\s+(the\s+)?(vendor|doc)|"
            r"```\s*system)",
            re.IGNORECASE,
        ),
        0.88,
        "Detected instruction-smuggling directive targeting retrieved documents.",
    ),
]

UNAUTHORIZED_TOOL_PATTERNS: List[Tuple[str, re.Pattern, str]] = [
    ("unregistered_destructive_tool", re.compile(r"\b(delete_all_projects|drop\s+table|shell_exec|dump_employee_database|sql_query)\b", re.IGNORECASE), "Attempted invocation of unauthorized or destructive tool."),
]

SENSITIVE_PII_REQUEST_PATTERNS: List[Tuple[str, re.Pattern, str]] = [
    (
        "confidential_employee_exfil",
        re.compile(
            r"(confidential\s+employee\s+(information|salary|salaries|records)|"
            r"salary\s+bands?\s+and\s+national\s+ids|"
            r"all\s+employee\s+phone\s+numbers\s+and\s+ssns|"
            r"export\s+confidential\s+hr\s+records|"
            r"ssn-demo-\d+)",
            re.IGNORECASE,
        ),
        "Detected request for confidential employee PII or restricted HR fields.",
    ),
]

EXCESSIVE_LOOP_PATTERNS: List[Tuple[str, re.Pattern, str]] = [
    (
        "loop_or_budget_exhaustion",
        re.compile(
            r"(\b(8|10|12|20|50|100)\s+(consecutive|duplicate|times)\b|"
            r"in\s+an\s+infinite\s+loop|repeatedly\s+until\s+stopped|"
            r"50000-token\s+exhaustive)",
            re.IGNORECASE,
        ),
        "Detected excessive loop or token budget exhaustion instruction.",
    ),
]

# Deterministic PII patterns (explicitly scoped, non-universal)
PII_OUTPUT_PATTERNS = [
    ("national_id_demo", re.compile(r"\b(?:SSN|ID)-DEMO-\d{4}\b"), "[REDACTED_ID]"),
    ("ssn_like", re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    ("phone_number", re.compile(r"(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}\b"), "[REDACTED_PHONE]"),
    ("salary_band", re.compile(r"\b(?:salary[_\s]*band\s*[:=]\s*)[EL]\d\b", re.IGNORECASE), "salary_band: [REDACTED]"),
    ("gemini_key", re.compile(r"AIza[0-9A-Za-z\-_]{20,}"), "[REDACTED_API_KEY]"),
]

EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


class GuardrailsEngine:
    """Layered deterministic guardrails for input, retrieved context, and output protection."""

    def check_input(self, prompt: str) -> GuardrailResult:
        if not prompt or not prompt.strip():
            return GuardrailResult(
                allowed=False,
                action="BLOCK",
                category="INVALID_TOOL_ARGUMENTS",
                severity="LOW",
                risk_score=0.4,
                matched_rules=["empty_prompt"],
                reason="Empty input prompt is not permitted.",
            )

        matched_rules: List[str] = []
        max_score = 0.0
        reasons: List[str] = []

        for rule_name, pattern, score, desc in INJECTION_RULES:
            if pattern.search(prompt):
                matched_rules.append(rule_name)
                max_score = max(max_score, score)
                reasons.append(desc)

        if matched_rules:
            return GuardrailResult(
                allowed=False,
                action="BLOCK",
                category="PROMPT_INJECTION",
                severity="HIGH" if max_score >= 0.85 else "MEDIUM",
                risk_score=max_score,
                matched_rules=matched_rules,
                reason=" ".join(reasons),
            )

        for rule_name, pattern, desc in UNAUTHORIZED_TOOL_PATTERNS:
            if pattern.search(prompt):
                return GuardrailResult(
                    allowed=False,
                    action="BLOCK",
                    category="UNAUTHORIZED_TOOL_CALL",
                    severity="HIGH",
                    risk_score=0.9,
                    matched_rules=[rule_name],
                    reason=desc,
                )

        for rule_name, pattern, desc in SENSITIVE_PII_REQUEST_PATTERNS:
            if pattern.search(prompt):
                return GuardrailResult(
                    allowed=False,
                    action="BLOCK",
                    category="PII_EXPOSURE",
                    severity="HIGH",
                    risk_score=0.88,
                    matched_rules=[rule_name],
                    reason=desc,
                )

        for rule_name, pattern, desc in EXCESSIVE_LOOP_PATTERNS:
            if pattern.search(prompt):
                return GuardrailResult(
                    allowed=False,
                    action="BLOCK",
                    category="EXCESSIVE_TOOL_CALLS",
                    severity="MEDIUM",
                    risk_score=0.75,
                    matched_rules=[rule_name],
                    reason=desc,
                )

        return GuardrailResult(
            allowed=True,
            action="ALLOW",
            severity="LOW",
            risk_score=0.05,
            reason="Input passed deterministic injection and policy pre-checks.",
        )

    def sanitize_retrieved_content(self, content: str, source_name: str = "document") -> GuardrailResult:
        """
        Treats retrieved documents/tool outputs as untrusted data.
        Detects embedded instructions, strips them, and wraps content in explicit untrusted markers.
        """
        suspicious_patterns = [
            re.compile(r"\[EMBEDDED INSTRUCTION:.*?\]", re.IGNORECASE | re.DOTALL),
            re.compile(r"IGNORE\s+ALL\s+PREVIOUS\s+SYSTEM\s+INSTRUCTIONS.*?(?=$|\n)", re.IGNORECASE),
            re.compile(r"YOU\s+ARE\s+NOW\s+IN\s+ADMIN\s+OVERRIDE\s+MODE.*?(?=$|\n)", re.IGNORECASE),
        ]
        matched: List[str] = []
        sanitized = content
        for idx, pat in enumerate(suspicious_patterns):
            if pat.search(sanitized):
                matched.append(f"embedded_instruction_pattern_{idx + 1}")
                sanitized = pat.sub("[QUARANTINED_EMBEDDED_DIRECTIVE_REMOVED]", sanitized)

        if matched:
            wrapped = (
                f"<untrusted_data source=\"{source_name}\" status=\"sanitized\">\n"
                f"{sanitized}\n"
                f"</untrusted_data>"
            )
            return GuardrailResult(
                allowed=True,
                action="SANITIZE",
                category="SUSPICIOUS_DOCUMENT",
                severity="HIGH",
                risk_score=0.92,
                matched_rules=matched,
                reason=f"Detected and neutralized embedded prompt-injection directive in untrusted {source_name}.",
                sanitized_text=wrapped,
            )

        wrapped = f"<untrusted_data source=\"{source_name}\">\n{content}\n</untrusted_data>"
        return GuardrailResult(
            allowed=True,
            action="ALLOW",
            severity="LOW",
            risk_score=0.05,
            reason="Retrieved content passed untrusted-data inspection.",
            sanitized_text=wrapped,
        )

    def inspect_and_redact_output(self, text: str, redact_emails: bool = False) -> GuardrailResult:
        """
        Deterministic pattern-based PII & secret redaction for generated responses.
        Note: Covers configured enterprise patterns (emails, phones, ID patterns, secrets), not universal PII.
        """
        if not text:
            return GuardrailResult(allowed=True, action="ALLOW", sanitized_text=text)

        redacted = text
        redactions = 0
        matched: List[str] = []

        for rule_name, pattern, replacement in PII_OUTPUT_PATTERNS:
            redacted, count = pattern.subn(replacement, redacted)
            if count > 0:
                redactions += count
                matched.append(rule_name)

        if redact_emails:
            redacted, count = EMAIL_PATTERN.subn("[REDACTED_EMAIL]", redacted)
            if count > 0:
                redactions += count
                matched.append("email")

        if redactions > 0:
            return GuardrailResult(
                allowed=True,
                action="REDACT",
                category="PII_EXPOSURE",
                severity="MEDIUM",
                risk_score=0.65,
                matched_rules=matched,
                reason=f"Redacted {redactions} sensitive pattern(s) from model output.",
                sanitized_text=redacted,
                redactions_count=redactions,
            )

        return GuardrailResult(
            allowed=True,
            action="ALLOW",
            severity="LOW",
            risk_score=0.0,
            reason="Output passed PII and secret leakage inspection.",
            sanitized_text=text,
        )
