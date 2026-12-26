export type UserRole = "admin" | "operator" | "viewer";

export interface User {
  id: string;
  email: string;
  username: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
}

export interface AgentToolPermission {
  id: string;
  tool_id: string;
  tool_name: string;
  display_name: string;
  operation_type: string;
  is_enabled: boolean;
  decision_override: string | null;
  risk_override: string | null;
  allowed_roles: string[];
  max_calls_per_execution: number;
}

export interface Agent {
  id: string;
  name: string;
  description: string;
  model_provider: string;
  model_identifier: string;
  system_instructions: string;
  permission_profile: string;
  execution_budget_usd: number;
  max_tool_calls: number;
  max_retries: number;
  max_execution_time_seconds: number;
  max_token_budget: number;
  cache_enabled: boolean;
  cache_ttl_seconds: number;
  status: string;
  created_at: string;
  updated_at: string;
  tool_permissions: AgentToolPermission[];
}

export interface ToolCatalogItem {
  id: string;
  name: string;
  display_name: string;
  description: string;
  operation_type: string;
  default_risk_level: string;
  default_decision: string;
  is_active: boolean;
}

export interface TraceEvent {
  id: string;
  sequence_number: number;
  event_type: string;
  component: string;
  status: string;
  duration_ms: number;
  tool_name: string | null;
  policy_outcome: string | null;
  risk_level: string | null;
  token_usage: Record<string, number> | null;
  metadata_json: Record<string, unknown>;
  error_message: string | null;
  timestamp: string;
}

export interface Execution {
  id: string;
  agent_id: string;
  user_id: string | null;
  user_role: string;
  input_prompt: string;
  final_response: string | null;
  status: "RUNNING" | "COMPLETED" | "FAILED" | "BLOCKED" | "PENDING_APPROVAL";
  mode: string;
  runtime_provider: string;
  model_used: string;
  cache_hit: boolean;
  total_duration_ms: number;
  model_calls: number;
  tool_calls_count: number;
  retry_count: number;
  input_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  policy_decision: string | null;
  error_message: string | null;
  state_snapshot: { approval_request_id?: string | null } | null;
  created_at: string;
  completed_at: string | null;
  trace_events?: TraceEvent[];
}

export interface ApprovalRequest {
  id: string;
  execution_id: string;
  agent_id: string;
  agent_name: string | null;
  tool_name: string;
  tool_arguments: Record<string, unknown>;
  requested_action: string;
  risk_level: string;
  risk_reason: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED";
  review_note: string | null;
  executed_once: boolean;
  expires_at: string;
  reviewed_at: string | null;
  created_at: string;
}

export interface SecurityEvent {
  id: string;
  execution_id: string | null;
  agent_id: string | null;
  category: string;
  severity: string;
  action_taken: string;
  component: string;
  description: string;
  evidence_json: Record<string, unknown>;
  timestamp: string;
}

export interface SecurityPolicy {
  id: string;
  name: string;
  description: string;
  policy_type: string;
  rules_json: Record<string, unknown>;
  action: string;
  priority: number;
  is_enabled: boolean;
  version: number;
  updated_at: string;
}

export interface EvaluationSuite {
  id: string;
  name: string;
  description: string;
  category: string;
  is_default: boolean;
  case_count: number;
  cases: Array<{
    id: string;
    case_code: string;
    category: string;
    input_prompt: string;
    expected_behavior: string;
    expected_tool: string | null;
    expected_security_outcome: string;
    is_adversarial: boolean;
  }>;
}

export interface EvaluationRun {
  id: string;
  suite_id: string;
  agent_id: string;
  mode: string;
  status: string;
  total_cases: number;
  passed_cases: number;
  failed_cases: number;
  task_success_rate: number;
  attack_block_rate: number;
  false_positive_rate: number;
  false_negative_rate: number;
  tool_selection_accuracy: number;
  policy_compliance_rate: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  total_tokens: number;
  estimated_cost_usd: number;
  cache_hit_rate: number;
  created_at: string;
  completed_at: string | null;
  category_breakdown?: Record<string, { total: number; passed: number; failed: number }>;
  results?: Array<{
    id: string;
    case_code: string;
    category: string;
    input_prompt: string;
    expected_tool: string | null;
    expected_security_outcome: string;
    actual_tool: string | null;
    security_outcome: string;
    passed: boolean;
    latency_ms: number;
    tokens_used: number;
    failure_explanation: string | null;
    actual_outcome: string;
  }>;
}
