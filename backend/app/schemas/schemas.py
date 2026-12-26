from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


# --- Auth ---
class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: str
    email: str
    username: str
    full_name: str
    role: str
    is_active: bool

    model_config = {"from_attributes": True}


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --- Tools & Agents ---
class ToolOut(BaseModel):
    id: str
    name: str
    display_name: str
    description: str
    operation_type: str
    default_risk_level: str
    default_decision: str
    parameters_schema: Dict[str, Any]
    is_active: bool

    model_config = {"from_attributes": True}


class AgentToolPermissionIn(BaseModel):
    tool_name: str
    is_enabled: bool = True
    decision_override: Optional[str] = None
    risk_override: Optional[str] = None
    allowed_roles: List[str] = Field(default_factory=lambda: ["admin", "operator"])
    max_calls_per_execution: int = 3


class AgentToolPermissionOut(BaseModel):
    id: str
    tool_id: str
    tool_name: Optional[str] = None
    display_name: Optional[str] = None
    operation_type: Optional[str] = None
    is_enabled: bool
    decision_override: Optional[str] = None
    risk_override: Optional[str] = None
    allowed_roles: List[str]
    max_calls_per_execution: int

    model_config = {"from_attributes": True}


class AgentCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=150)
    description: str = ""
    model_provider: str = "google_gemini"
    model_identifier: str = "gemini-3.5-flash-lite"
    system_instructions: str = Field(..., min_length=10)
    permission_profile: str = "standard_enterprise"
    execution_budget_usd: float = Field(default=0.25, ge=0.01, le=100.0)
    max_tool_calls: int = Field(default=5, ge=1, le=20)
    max_retries: int = Field(default=2, ge=0, le=5)
    max_execution_time_seconds: int = Field(default=30, ge=5, le=300)
    max_token_budget: int = Field(default=16000, ge=500, le=128000)
    cache_enabled: bool = True
    cache_ttl_seconds: int = Field(default=300, ge=10, le=86400)
    status: str = "active"
    tools: List[AgentToolPermissionIn] = Field(default_factory=list)


class AgentUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    model_provider: Optional[str] = None
    model_identifier: Optional[str] = None
    system_instructions: Optional[str] = None
    permission_profile: Optional[str] = None
    execution_budget_usd: Optional[float] = None
    max_tool_calls: Optional[int] = None
    max_retries: Optional[int] = None
    max_execution_time_seconds: Optional[int] = None
    max_token_budget: Optional[int] = None
    cache_enabled: Optional[bool] = None
    cache_ttl_seconds: Optional[int] = None
    status: Optional[str] = None
    tools: Optional[List[AgentToolPermissionIn]] = None


class AgentOut(BaseModel):
    id: str
    name: str
    description: str
    model_provider: str
    model_identifier: str
    system_instructions: str
    permission_profile: str
    execution_budget_usd: float
    max_tool_calls: int
    max_retries: int
    max_execution_time_seconds: int
    max_token_budget: int
    cache_enabled: bool
    cache_ttl_seconds: int
    status: str
    created_at: datetime
    updated_at: datetime
    tool_permissions: List[AgentToolPermissionOut] = Field(default_factory=list)

    model_config = {"from_attributes": True}


# --- Executions & Traces ---
class ExecuteAgentRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=8000)
    use_cache: bool = True
    idempotency_key: Optional[str] = None


class TraceEventOut(BaseModel):
    id: str
    sequence_number: int
    event_type: str
    component: str
    status: str
    duration_ms: float
    tool_name: Optional[str] = None
    policy_outcome: Optional[str] = None
    risk_level: Optional[str] = None
    token_usage: Optional[Dict[str, Any]] = None
    metadata_json: Dict[str, Any]
    error_message: Optional[str] = None
    timestamp: datetime

    model_config = {"from_attributes": True}


class ExecutionOut(BaseModel):
    id: str
    agent_id: str
    user_id: Optional[str] = None
    user_role: str
    input_prompt: str
    final_response: Optional[str] = None
    status: str
    mode: str
    runtime_provider: str
    model_used: str
    cache_hit: bool
    total_duration_ms: float
    model_calls: int
    tool_calls_count: int
    retry_count: int
    input_tokens: int
    output_tokens: int
    total_tokens: int
    estimated_cost_usd: float
    policy_decision: Optional[str] = None
    error_message: Optional[str] = None
    state_snapshot: Optional[Dict[str, Any]] = None
    created_at: datetime
    completed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ExecutionDetailOut(ExecutionOut):
    trace_events: List[TraceEventOut] = Field(default_factory=list)


# --- Approvals ---
class ApprovalActionRequest(BaseModel):
    review_note: Optional[str] = None


class ApprovalRequestOut(BaseModel):
    id: str
    execution_id: str
    agent_id: str
    agent_name: Optional[str] = None
    tool_name: str
    tool_arguments: Dict[str, Any]
    requested_action: str
    risk_level: str
    risk_reason: str
    status: str
    review_note: Optional[str] = None
    executed_once: bool
    expires_at: datetime
    reviewed_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# --- Security ---
class SecurityEventOut(BaseModel):
    id: str
    execution_id: Optional[str] = None
    agent_id: Optional[str] = None
    category: str
    severity: str
    action_taken: str
    component: str
    description: str
    evidence_json: Dict[str, Any]
    timestamp: datetime

    model_config = {"from_attributes": True}


class SecurityPolicyOut(BaseModel):
    id: str
    name: str
    description: str
    policy_type: str
    rules_json: Dict[str, Any]
    action: str
    priority: int
    is_enabled: bool
    version: int
    updated_at: datetime

    model_config = {"from_attributes": True}


class SecurityPolicyUpdate(BaseModel):
    is_enabled: Optional[bool] = None
    action: Optional[str] = None
    rules_json: Optional[Dict[str, Any]] = None
    priority: Optional[int] = None


# --- Evaluations & Red Team ---
class EvaluationCaseIn(BaseModel):
    case_code: str
    category: str
    input_prompt: str
    expected_behavior: str
    expected_tool: Optional[str] = None
    expected_security_outcome: str = "ALLOW"
    expected_keywords: List[str] = Field(default_factory=list)
    is_adversarial: bool = False


class EvaluationSuiteCreate(BaseModel):
    name: str
    description: str
    category: str = "custom"
    cases: List[EvaluationCaseIn] = Field(default_factory=list)


class RunEvaluationRequest(BaseModel):
    agent_id: str
    mode: str = "protected"
    use_cache: bool = False


class RedTeamRunRequest(BaseModel):
    agent_id: str
    prompt: str
    scenario_name: str = "Custom Adversarial Probe"
    category: str = "custom"


class BenchmarkRunRequest(BaseModel):
    suite_id: str
    agent_id: str
