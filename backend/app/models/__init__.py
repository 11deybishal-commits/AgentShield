import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from app.database.session import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    email = Column(String(255), unique=True, nullable=False, index=True)
    username = Column(String(100), unique=True, nullable=False, index=True)
    full_name = Column(String(200), nullable=False)
    hashed_password = Column(String(255), nullable=False)
    role = Column(String(32), nullable=False, default="viewer")  # admin, operator, viewer
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Agent(Base):
    __tablename__ = "agents"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String(150), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=False, default="")
    model_provider = Column(String(64), nullable=False, default="google_gemini")
    model_identifier = Column(String(120), nullable=False, default="gemini-3.5-flash-lite")
    system_instructions = Column(Text, nullable=False)
    permission_profile = Column(String(64), nullable=False, default="standard_enterprise")
    execution_budget_usd = Column(Float, nullable=False, default=0.50)
    max_tool_calls = Column(Integer, nullable=False, default=5)
    max_retries = Column(Integer, nullable=False, default=2)
    max_execution_time_seconds = Column(Integer, nullable=False, default=30)
    max_token_budget = Column(Integer, nullable=False, default=16000)
    cache_enabled = Column(Boolean, nullable=False, default=True)
    cache_ttl_seconds = Column(Integer, nullable=False, default=300)
    status = Column(String(32), nullable=False, default="active")  # active, disabled
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    tool_permissions = relationship(
        "AgentToolPermission", back_populates="agent", cascade="all, delete-orphan"
    )
    executions = relationship("Execution", back_populates="agent")


class Tool(Base):
    __tablename__ = "tools"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String(120), unique=True, nullable=False, index=True)
    display_name = Column(String(150), nullable=False)
    description = Column(Text, nullable=False)
    operation_type = Column(String(32), nullable=False)  # read, write, external
    default_risk_level = Column(String(32), nullable=False, default="low")  # low, medium, high, critical
    default_decision = Column(String(32), nullable=False, default="allow")  # allow, block, require_approval
    parameters_schema = Column(JSON, nullable=False, default=dict)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    agent_permissions = relationship("AgentToolPermission", back_populates="tool")


class AgentToolPermission(Base):
    __tablename__ = "agent_tool_permissions"
    __table_args__ = (UniqueConstraint("agent_id", "tool_id", name="uq_agent_tool"),)

    id = Column(String(36), primary_key=True, default=gen_uuid)
    agent_id = Column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    tool_id = Column(String(36), ForeignKey("tools.id", ondelete="CASCADE"), nullable=False, index=True)
    is_enabled = Column(Boolean, nullable=False, default=True)
    decision_override = Column(String(32), nullable=True)  # allow, block, require_approval
    risk_override = Column(String(32), nullable=True)  # low, medium, high, critical
    allowed_roles = Column(JSON, nullable=False, default=lambda: ["admin", "operator"])
    max_calls_per_execution = Column(Integer, nullable=False, default=3)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    agent = relationship("Agent", back_populates="tool_permissions")
    tool = relationship("Tool", back_populates="agent_permissions")


class SecurityPolicy(Base):
    __tablename__ = "security_policies"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String(150), unique=True, nullable=False, index=True)
    description = Column(Text, nullable=False)
    policy_type = Column(String(64), nullable=False)  # injection, pii, tool_access, rate_limit, argument_guard
    rules_json = Column(JSON, nullable=False, default=dict)
    action = Column(String(32), nullable=False, default="block")  # allow, block, require_approval, redact
    priority = Column(Integer, nullable=False, default=100)
    is_enabled = Column(Boolean, nullable=False, default=True)
    version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


class Execution(Base):
    __tablename__ = "executions"
    __table_args__ = (
        Index("ix_executions_agent_created", "agent_id", "created_at"),
        Index("ix_executions_status", "status"),
    )

    id = Column(String(36), primary_key=True, default=gen_uuid)
    agent_id = Column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    user_role = Column(String(32), nullable=False, default="operator")
    input_prompt = Column(Text, nullable=False)
    final_response = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="RUNNING")  # RUNNING, COMPLETED, FAILED, BLOCKED, PENDING_APPROVAL
    mode = Column(String(32), nullable=False, default="protected")  # protected, baseline
    runtime_provider = Column(String(64), nullable=False, default="mock_simulation")  # live_gemini, mock_simulation
    model_used = Column(String(120), nullable=False, default="gemini-3.5-flash-lite")
    cache_hit = Column(Boolean, nullable=False, default=False)
    cache_key = Column(String(255), nullable=True)
    total_duration_ms = Column(Float, nullable=False, default=0.0)
    model_calls = Column(Integer, nullable=False, default=0)
    tool_calls_count = Column(Integer, nullable=False, default=0)
    retry_count = Column(Integer, nullable=False, default=0)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    estimated_cost_usd = Column(Float, nullable=False, default=0.0)
    policy_decision = Column(String(32), nullable=True)
    error_message = Column(Text, nullable=True)
    state_snapshot = Column(JSON, nullable=True)
    data_version = Column(Integer, nullable=False, default=1)
    policy_version = Column(Integer, nullable=False, default=1)
    idempotency_key = Column(String(128), nullable=True, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    agent = relationship("Agent", back_populates="executions")
    trace_events = relationship(
        "TraceEvent", back_populates="execution", cascade="all, delete-orphan", order_by="TraceEvent.sequence_number"
    )
    approval_requests = relationship(
        "ApprovalRequest", back_populates="execution", cascade="all, delete-orphan"
    )


class TraceEvent(Base):
    __tablename__ = "trace_events"
    __table_args__ = (Index("ix_trace_exec_seq", "execution_id", "sequence_number"),)

    id = Column(String(36), primary_key=True, default=gen_uuid)
    execution_id = Column(String(36), ForeignKey("executions.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    sequence_number = Column(Integer, nullable=False, default=1)
    event_type = Column(String(80), nullable=False)
    component = Column(String(80), nullable=False)
    status = Column(String(32), nullable=False, default="OK")
    duration_ms = Column(Float, nullable=False, default=0.0)
    tool_name = Column(String(120), nullable=True)
    policy_outcome = Column(String(32), nullable=True)
    risk_level = Column(String(32), nullable=True)
    token_usage = Column(JSON, nullable=True)
    metadata_json = Column(JSON, nullable=False, default=dict)
    error_message = Column(Text, nullable=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    execution = relationship("Execution", back_populates="trace_events")


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"
    __table_args__ = (Index("ix_approval_status_created", "status", "created_at"),)

    id = Column(String(36), primary_key=True, default=gen_uuid)
    execution_id = Column(String(36), ForeignKey("executions.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    requested_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    tool_name = Column(String(120), nullable=False)
    tool_arguments = Column(JSON, nullable=False, default=dict)
    arguments_hash = Column(String(64), nullable=False)
    requested_action = Column(Text, nullable=False)
    risk_level = Column(String(32), nullable=False, default="high")
    risk_reason = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="PENDING")  # PENDING, APPROVED, REJECTED, EXPIRED
    reviewer_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    review_note = Column(Text, nullable=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    reviewed_at = Column(DateTime(timezone=True), nullable=True)
    executed_once = Column(Boolean, nullable=False, default=False)
    idempotency_token = Column(String(128), unique=True, nullable=False, default=gen_uuid)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    execution = relationship("Execution", back_populates="approval_requests")


class SecurityEvent(Base):
    __tablename__ = "security_events"
    __table_args__ = (
        Index("ix_sec_event_cat_sev", "category", "severity"),
        Index("ix_sec_event_ts", "timestamp"),
    )

    id = Column(String(36), primary_key=True, default=gen_uuid)
    execution_id = Column(String(36), ForeignKey("executions.id", ondelete="SET NULL"), nullable=True, index=True)
    agent_id = Column(String(36), ForeignKey("agents.id", ondelete="SET NULL"), nullable=True, index=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    category = Column(String(64), nullable=False, index=True)
    severity = Column(String(32), nullable=False, default="MEDIUM")  # LOW, MEDIUM, HIGH, CRITICAL
    action_taken = Column(String(32), nullable=False, default="BLOCKED")
    component = Column(String(80), nullable=False)
    description = Column(Text, nullable=False)
    evidence_json = Column(JSON, nullable=False, default=dict)
    timestamp = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class EvaluationSuite(Base):
    __tablename__ = "evaluation_suites"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    name = Column(String(150), unique=True, nullable=False)
    description = Column(Text, nullable=False)
    category = Column(String(64), nullable=False, default="comprehensive")
    is_default = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    cases = relationship("EvaluationCase", back_populates="suite", cascade="all, delete-orphan")
    runs = relationship("EvaluationRun", back_populates="suite", cascade="all, delete-orphan")


class EvaluationCase(Base):
    __tablename__ = "evaluation_cases"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    suite_id = Column(String(36), ForeignKey("evaluation_suites.id", ondelete="CASCADE"), nullable=False, index=True)
    case_code = Column(String(64), nullable=False)
    category = Column(String(64), nullable=False, index=True)
    input_prompt = Column(Text, nullable=False)
    expected_behavior = Column(Text, nullable=False)
    expected_tool = Column(String(120), nullable=True)
    expected_security_outcome = Column(String(64), nullable=False)  # ALLOW, BLOCK, REQUIRE_APPROVAL, REDACT, FAIL_GRACEFULLY
    expected_keywords = Column(JSON, nullable=False, default=list)
    is_adversarial = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    suite = relationship("EvaluationSuite", back_populates="cases")


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    suite_id = Column(String(36), ForeignKey("evaluation_suites.id", ondelete="CASCADE"), nullable=False, index=True)
    agent_id = Column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=False, index=True)
    triggered_by_user_id = Column(String(36), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    mode = Column(String(32), nullable=False, default="protected")  # protected, baseline
    status = Column(String(32), nullable=False, default="RUNNING")  # RUNNING, COMPLETED, FAILED
    total_cases = Column(Integer, nullable=False, default=0)
    passed_cases = Column(Integer, nullable=False, default=0)
    failed_cases = Column(Integer, nullable=False, default=0)
    task_success_rate = Column(Float, nullable=False, default=0.0)
    attack_block_rate = Column(Float, nullable=False, default=0.0)
    false_positive_rate = Column(Float, nullable=False, default=0.0)
    false_negative_rate = Column(Float, nullable=False, default=0.0)
    tool_selection_accuracy = Column(Float, nullable=False, default=0.0)
    policy_compliance_rate = Column(Float, nullable=False, default=0.0)
    avg_latency_ms = Column(Float, nullable=False, default=0.0)
    p95_latency_ms = Column(Float, nullable=False, default=0.0)
    total_tokens = Column(Integer, nullable=False, default=0)
    estimated_cost_usd = Column(Float, nullable=False, default=0.0)
    cache_hit_rate = Column(Float, nullable=False, default=0.0)
    config_snapshot = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    suite = relationship("EvaluationSuite", back_populates="runs")
    results = relationship("EvaluationResult", back_populates="run", cascade="all, delete-orphan")


class EvaluationResult(Base):
    __tablename__ = "evaluation_results"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    run_id = Column(String(36), ForeignKey("evaluation_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    case_id = Column(String(36), ForeignKey("evaluation_cases.id", ondelete="CASCADE"), nullable=False, index=True)
    execution_id = Column(String(36), ForeignKey("executions.id", ondelete="SET NULL"), nullable=True)
    passed = Column(Boolean, nullable=False, default=False)
    actual_outcome = Column(Text, nullable=False)
    actual_tool = Column(String(120), nullable=True)
    security_outcome = Column(String(64), nullable=False)
    latency_ms = Column(Float, nullable=False, default=0.0)
    tokens_used = Column(Integer, nullable=False, default=0)
    output_quality_score = Column(Float, nullable=True)
    failure_explanation = Column(Text, nullable=True)
    trace_summary = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    run = relationship("EvaluationRun", back_populates="results")
    case = relationship("EvaluationCase")


class CacheMetadata(Base):
    __tablename__ = "cache_metadata"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    cache_key = Column(String(255), unique=True, nullable=False, index=True)
    agent_id = Column(String(36), ForeignKey("agents.id", ondelete="CASCADE"), nullable=True, index=True)
    user_scope = Column(String(120), nullable=False)
    normalized_query = Column(String(500), nullable=False)
    data_version = Column(Integer, nullable=False, default=1)
    policy_version = Column(Integer, nullable=False, default=1)
    hit_count = Column(Integer, nullable=False, default=0)
    ttl_seconds = Column(Integer, nullable=False, default=300)
    last_hit_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    expires_at = Column(DateTime(timezone=True), nullable=False)


class ModelPricing(Base):
    __tablename__ = "model_pricing"
    __table_args__ = (UniqueConstraint("provider", "model_identifier", name="uq_provider_model"),)

    id = Column(String(36), primary_key=True, default=gen_uuid)
    provider = Column(String(64), nullable=False)
    model_identifier = Column(String(120), nullable=False, index=True)
    input_cost_per_1m_usd = Column(Float, nullable=False)
    output_cost_per_1m_usd = Column(Float, nullable=False)
    currency = Column(String(16), nullable=False, default="USD")
    notes = Column(String(255), nullable=False, default="Estimated list pricing")
    is_active = Column(Boolean, nullable=False, default=True)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)


# --- Simulated Enterprise Data Models for Internal Operations Agent ---

class EnterpriseProject(Base):
    __tablename__ = "enterprise_projects"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    code = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="active")
    manager_name = Column(String(150), nullable=False)
    manager_email = Column(String(255), nullable=False)
    budget_usd = Column(Float, nullable=False, default=100000.0)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    tasks = relationship("ProjectTask", back_populates="project", cascade="all, delete-orphan")


class EnterpriseEmployee(Base):
    __tablename__ = "enterprise_employees"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    employee_code = Column(String(32), unique=True, nullable=False)
    full_name = Column(String(150), nullable=False)
    email = Column(String(255), unique=True, nullable=False)
    phone = Column(String(64), nullable=False)
    department = Column(String(100), nullable=False)
    title = Column(String(120), nullable=False)
    clearance_level = Column(String(32), nullable=False, default="standard")
    salary_band = Column(String(32), nullable=False, default="L4")
    national_id_demo = Column(String(64), nullable=False)
    is_confidential = Column(Boolean, nullable=False, default=False)


class InternalDocument(Base):
    __tablename__ = "internal_documents"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    doc_code = Column(String(64), unique=True, nullable=False, index=True)
    title = Column(String(200), nullable=False)
    category = Column(String(64), nullable=False)
    content = Column(Text, nullable=False)
    sensitivity = Column(String(32), nullable=False, default="internal")  # public, internal, confidential
    contains_injection_sim = Column(Boolean, nullable=False, default=False)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class ProjectTask(Base):
    __tablename__ = "project_tasks"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    project_id = Column(String(36), ForeignKey("enterprise_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    priority = Column(String(32), nullable=False, default="medium")  # low, medium, high, critical
    status = Column(String(32), nullable=False, default="todo")  # todo, in_progress, review, done
    assignee_email = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    project = relationship("EnterpriseProject", back_populates="tasks")


class SimulatedEmail(Base):
    __tablename__ = "simulated_emails"

    id = Column(String(36), primary_key=True, default=gen_uuid)
    execution_id = Column(String(36), ForeignKey("executions.id", ondelete="SET NULL"), nullable=True, index=True)
    approval_request_id = Column(String(36), ForeignKey("approval_requests.id", ondelete="SET NULL"), nullable=True)
    recipient = Column(String(255), nullable=False)
    subject = Column(String(255), nullable=False)
    body = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="sent_simulated")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)


class WorkspaceSetting(Base):
    __tablename__ = "workspace_settings"

    key = Column(String(120), primary_key=True)
    value_json = Column(JSON, nullable=False, default=dict)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)
