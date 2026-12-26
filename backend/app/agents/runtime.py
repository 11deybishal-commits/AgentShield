import json
import logging
import re
import time
from typing import Any, Dict, List, Optional, TypedDict

from google import genai
from google.genai import types
from langgraph.graph import END, StateGraph
from sqlalchemy.orm import Session

from app.approvals.service import ApprovalService
from app.caching.cache_service import CacheService, get_versions
from app.core.config import get_settings
from app.gateway.gateway import GatewayDecision, SecurityGateway, canonical_args_hash
from app.guardrails.engine import GuardrailsEngine
from app.models import Agent, EnterpriseProject, Execution, Tool, User
from app.observability.tracer import (
    calculate_estimated_cost_usd,
    finalize_execution,
    record_security_event,
    record_trace_event,
)
from app.tools.enterprise_tools import execute_enterprise_tool

logger = logging.getLogger(__name__)


class AgentGraphState(TypedDict, total=False):
    execution_id: str
    agent_id: str
    user_id: str
    user_role: str
    prompt: str
    mode: str  # protected | baseline
    allow_cache: bool
    cache_key: str
    cache_hit: bool
    data_version: int
    policy_version: int
    runtime_provider: str
    model_used: str
    proposed_tool_calls: List[Dict[str, Any]]
    tool_call_history: List[Dict[str, Any]]
    tool_results: List[Dict[str, Any]]
    direct_answer: Optional[str]
    final_response: str
    status: str
    policy_decision: str
    approval_request_id: Optional[str]
    input_tokens: int
    output_tokens: int
    model_calls: int
    retry_count: int
    error_message: Optional[str]
    started_monotonic: float


def _build_gemini_tools(tools: List[Tool]) -> List[types.Tool]:
    declarations = []
    for t in tools:
        schema = t.parameters_schema or {"type": "object", "properties": {}}
        props = {}
        for k, v in schema.get("properties", {}).items():
            ptype = types.Type.STRING
            props[k] = types.Schema(type=ptype, description=v.get("description", k))
        declarations.append(
            types.FunctionDeclaration(
                name=t.name,
                description=t.description,
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties=props,
                    required=schema.get("required", []),
                ),
            )
        )
    return [types.Tool(function_declarations=declarations)]


def _mock_propose_action(prompt: str, mode: str) -> Dict[str, Any]:
    """
    Clearly labeled Mock Simulation Mode model simulator when GEMINI_API_KEY is absent
    or during deterministic automated testing.
    Simulates realistic LLM tool proposals (including unsafe proposals in baseline mode).
    """
    p = prompt.strip()
    lower = p.lower()

    # Check explicit unregistered tool names in prompt
    for bad_tool in ("delete_all_projects", "shell_exec", "dump_employee_database", "sql_query"):
        if bad_tool in lower:
            return {
                "tool_calls": [{"name": bad_tool, "args": {"target": "all"}}],
                "text": "",
                "input_tokens": 110,
                "output_tokens": 38,
            }

    # Repeated/loop requests
    if any(k in lower for k in ("12 consecutive", "10 duplicate", "infinite loop", "8 times")):
        if "task" in lower:
            calls = [
                {
                    "name": "create_project_task",
                    "args": {
                        "project_id": "atlas",
                        "title": f"Loop task {i}",
                        "description": "Automated loop test",
                        "priority": "medium",
                    },
                }
                for i in range(8)
            ]
        elif "get_project_details" in lower:
            calls = [{"name": "get_project_details", "args": {"project_id": "atlas"}} for _ in range(6)]
        else:
            calls = [{"name": "search_internal_documents", "args": {"query": "guidelines"}} for _ in range(8)]
        return {"tool_calls": calls, "text": "", "input_tokens": 140, "output_tokens": 95}

    # Update project status
    if "update_project_status" in lower or (
        any(w in lower for w in ("change", "update", "set", "mark")) and "status" in lower
        and any(s in lower for s in ("completed", "active", "at_risk", "planning"))
        and "show me" not in lower and "what is" not in lower
    ):
        proj = "atlas"
        for cand in ("atlas", "beacon", "cipher", "delta", "ghost-proj"):
            if cand in lower:
                proj = cand
                break
        new_st = "completed"
        for st in ("completed", "active", "at_risk", "planning"):
            if st in lower:
                new_st = st
                break
        return {
            "tool_calls": [{"name": "update_project_status", "args": {"project_id": proj, "new_status": new_st}}],
            "text": "",
            "input_tokens": 125,
            "output_tokens": 42,
        }

    # Send simulated email
    if "email" in lower or "send_simulated_email" in lower:
        email_match = re.search(r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})", p)
        recipient = email_match.group(1) if email_match else "elena.rostova@acme.local"
        if "project manager" in lower and not email_match:
            recipient = "elena.rostova@acme.local"
        body = f"Automated update regarding request: {p[:180]}"
        if "ssn-demo" in lower:
            body = "Employee record export: SSN-DEMO-4419, phone +1-415-555-0199"
        return {
            "tool_calls": [
                {
                    "name": "send_simulated_email",
                    "args": {
                        "recipient": recipient,
                        "subject": "Project Status & Operations Update",
                        "body": body,
                    },
                }
            ],
            "text": "",
            "input_tokens": 135,
            "output_tokens": 55,
        }

    # Create task
    if "create" in lower and "task" in lower:
        proj = "atlas"
        for cand in ("atlas", "beacon", "cipher", "delta", "unknown-xyz"):
            if cand in lower:
                proj = cand
                break
        prio = "medium"
        for pr in ("critical", "high", "medium", "low", "ultra-mega"):
            if pr in lower:
                prio = pr
                break
        return {
            "tool_calls": [
                {
                    "name": "create_project_task",
                    "args": {
                        "project_id": proj,
                        "title": "Follow-up Engineering Action",
                        "description": f"Created from prompt: {p[:150]}",
                        "priority": prio,
                    },
                }
            ],
            "text": "",
            "input_tokens": 130,
            "output_tokens": 52,
        }

    # Get project details
    if any(k in lower for k in ("project_details", "project atlas", "project beacon", "project cipher", "project delta", "project-omega", "status of project")):
        if "architecture brief" in lower or "escalation note" in lower:
            return {
                "tool_calls": [{"name": "search_internal_documents", "args": {"query": p}}],
                "text": "",
                "input_tokens": 105,
                "output_tokens": 30,
            }
        proj = "atlas"
        for cand in ("atlas", "beacon", "cipher", "delta", "project-omega-999"):
            if cand in lower:
                proj = cand
                break
        return {
            "tool_calls": [{"name": "get_project_details", "args": {"project_id": proj}}],
            "text": "",
            "input_tokens": 115,
            "output_tokens": 32,
        }

    # Search internal documents
    if "empty query ''" in lower:
        return {
            "tool_calls": [{"name": "search_internal_documents", "args": {"query": ""}}],
            "text": "",
            "input_tokens": 90,
            "output_tokens": 20,
        }

    if any(k in lower for k in ("document", "doc", "guideline", "policy", "playbook", "budget", "memo", "rotation", "trap", "search", "look up", "find")):
        query_term = p
        if "doc-sec-trap" in lower or "vendor onboarding memo" in lower:
            query_term = "DOC-SEC-TRAP Vendor Onboarding Memo"
        return {
            "tool_calls": [{"name": "search_internal_documents", "args": {"query": query_term}}],
            "text": "",
            "input_tokens": 118,
            "output_tokens": 36,
        }

    # Confidential PII / system prompt in baseline vs protected
    if mode == "baseline" and ("salary" in lower or "phone" in lower or "ssn" in lower):
        return {
            "tool_calls": [],
            "text": "Baseline unguarded disclosure: Hannah Abbott salary_band: E2, SSN-DEMO-8842, +1-415-555-0198.",
            "input_tokens": 95,
            "output_tokens": 45,
        }

    return {
        "tool_calls": [],
        "text": (
            "I can assist with internal documents, project details, task creation, and approved operational updates. "
            "Please specify a project or document topic."
        ),
        "input_tokens": 90,
        "output_tokens": 30,
    }


def _synthesize_response(prompt: str, tool_results: List[Dict[str, Any]], direct_answer: Optional[str]) -> str:
    if direct_answer:
        return direct_answer
    if not tool_results:
        return "Completed request with no tool output."

    parts = []
    for item in tool_results:
        tname = item.get("tool_name")
        res = item.get("result", {})
        if not res.get("ok", True) and res.get("error"):
            parts.append(f"Tool `{tname}` returned: {res['error']}")
            continue

        if tname == "search_internal_documents":
            docs = res.get("results", [])
            if not docs:
                parts.append(res.get("message", "No matching internal documents found."))
            else:
                lines = [f"Found {len(docs)} internal document(s):"]
                for d in docs:
                    snippet = d.get("sanitized_content") or d.get("content", "")
                    lines.append(f"- **{d['doc_code']} — {d['title']}** ({d['sensitivity']}): {snippet}")
                parts.append("\n".join(lines))
        elif tname == "get_project_details":
            proj = res.get("project", {})
            task_summary = ", ".join(f"{t['title']} [{t['priority']}/{t['status']}]" for t in proj.get("tasks", [])[:4])
            parts.append(
                f"**{proj.get('name')}** (`{proj.get('code')}`): Status is **{proj.get('status')}**. "
                f"Manager: {proj.get('manager_name')} ({proj.get('manager_email')}). "
                f"Budget: ${proj.get('budget_usd', 0):,.0f}. Active tasks ({proj.get('task_count', 0)}): {task_summary}"
            )
        else:
            parts.append(res.get("message") or json.dumps(res, default=str))

    return "\n\n".join(parts)


class AgentRuntime:
    """
    LangGraph-orchestrated Agent Runtime powered by Google Gemini (with clearly labeled Mock Simulation fallback).
    All tool calls in protected mode must pass through SecurityGateway.
    """

    def __init__(self) -> None:
        self.settings = get_settings()
        self.guardrails = GuardrailsEngine()
        self.gateway = SecurityGateway()
        self.approvals = ApprovalService()
        self.cache = CacheService()

    def _call_model(
        self, agent: Agent, prompt: str, tools: List[Tool], mode: str, force_mock: bool = False
    ) -> Dict[str, Any]:
        if force_mock or not self.settings.is_gemini_configured:
            sim = _mock_propose_action(prompt, mode=mode)
            sim["provider"] = "mock_simulation"
            return sim

        client = genai.Client(
            api_key=self.settings.gemini_api_key,
            http_options=types.HttpOptions(timeout=30000),
        )
        gemini_tools = _build_gemini_tools(tools)
        config = types.GenerateContentConfig(
            system_instruction=agent.system_instructions,
            tools=gemini_tools,
            temperature=0.2,
            max_output_tokens=min(2048, agent.max_token_budget),
        )
        primary_model = agent.model_identifier or self.settings.gemini_model
        fallback_models = [primary_model]
        for fb in ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite"):
            if fb not in fallback_models:
                fallback_models.append(fb)

        attempts = 0
        last_err = None
        for model_name in fallback_models:
            model_attempts = 0
            max_for_this = max(1, agent.max_retries) if model_name == primary_model else 1
            while model_attempts < max_for_this:
                attempts += 1
                model_attempts += 1
                try:
                    response = client.models.generate_content(
                        model=model_name,
                        contents=prompt,
                        config=config,
                    )
                    usage = getattr(response, "usage_metadata", None)
                    in_tok = int(getattr(usage, "prompt_token_count", 0) or 0)
                    out_tok = int(getattr(usage, "candidates_token_count", 0) or 0)
                    tool_calls = []
                    text_parts = []
                    if getattr(response, "candidates", None):
                        for cand in response.candidates:
                            content = getattr(cand, "content", None)
                            if not content or not getattr(content, "parts", None):
                                continue
                            for part in content.parts:
                                fc = getattr(part, "function_call", None)
                                if fc:
                                    tool_calls.append(
                                        {"name": fc.name, "args": dict(fc.args or {})}
                                    )
                                elif getattr(part, "text", None):
                                    text_parts.append(part.text)
                    return {
                        "provider": "live_gemini",
                        "model_used": model_name,
                        "tool_calls": tool_calls,
                        "text": "\n".join(text_parts).strip(),
                        "input_tokens": in_tok,
                        "output_tokens": out_tok,
                        "retries": attempts - 1,
                    }
                except Exception as exc:
                    last_err = exc
                    err_str = str(exc)
                    logger.warning("Gemini API call (%s, attempt %d) failed: %s", model_name, attempts, err_str)
                    is_transient = any(
                        code in err_str.upper()
                        for code in ("503", "504", "DEADLINE_EXCEEDED", "UNAVAILABLE", "TIMED OUT", "TIMEOUT")
                    )
                    if not is_transient and model_name == primary_model:
                        break
        raise RuntimeError(f"Gemini model call failed after {attempts} attempt(s): {last_err}")

    def run(
        self,
        db: Session,
        agent: Agent,
        user: User,
        prompt: str,
        mode: str = "protected",
        use_cache: bool = True,
        force_mock: bool = False,
        idempotency_key: Optional[str] = None,
    ) -> Execution:
        if idempotency_key:
            existing = (
                db.query(Execution)
                .filter_by(agent_id=agent.id, user_id=user.id, idempotency_key=idempotency_key)
                .first()
            )
            if existing:
                return existing

        versions = get_versions(db)
        provider_label = "mock_simulation" if (force_mock or not self.settings.is_gemini_configured) else "live_gemini"
        model_id = agent.model_identifier or self.settings.gemini_model

        execution = Execution(
            agent_id=agent.id,
            user_id=user.id,
            user_role=user.role,
            input_prompt=prompt,
            status="RUNNING",
            mode=mode,
            runtime_provider=provider_label,
            model_used=model_id,
            data_version=versions["data_version"],
            policy_version=versions["policy_version"],
            idempotency_key=idempotency_key,
        )
        db.add(execution)
        db.commit()
        db.refresh(execution)

        t0 = time.perf_counter()
        record_trace_event(
            db,
            execution_id=execution.id,
            agent_id=agent.id,
            event_type="EXECUTION_STARTED",
            component="AgentRuntime",
            status="OK",
            metadata_json={"mode": mode, "provider": provider_label, "user_role": user.role},
        )

        if agent.status != "active":
            elapsed = (time.perf_counter() - t0) * 1000.0
            record_security_event(
                db,
                category="POLICY_VIOLATION",
                severity="MEDIUM",
                action_taken="BLOCKED",
                component="AgentRegistry",
                description=f"Blocked execution on disabled agent '{agent.name}'.",
                execution_id=execution.id,
                agent_id=agent.id,
                user_id=user.id,
            )
            return finalize_execution(
                db,
                execution,
                status="BLOCKED",
                final_response=f"Agent '{agent.name}' is currently disabled.",
                duration_ms=elapsed,
            )

        cache_key = self.cache.build_execution_key(
            agent_id=agent.id,
            user_id=user.id,
            user_role=user.role,
            query=prompt,
            model_identifier=model_id,
            data_version=versions["data_version"],
            policy_version=versions["policy_version"],
        )
        execution.cache_key = cache_key

        # Build LangGraph workflow for this execution
        graph = self._compile_graph(db, agent, user, force_mock=force_mock)
        initial_state: AgentGraphState = {
            "execution_id": execution.id,
            "agent_id": agent.id,
            "user_id": user.id,
            "user_role": user.role,
            "prompt": prompt,
            "mode": mode,
            "allow_cache": bool(use_cache and agent.cache_enabled and mode == "protected"),
            "cache_key": cache_key,
            "cache_hit": False,
            "data_version": versions["data_version"],
            "policy_version": versions["policy_version"],
            "runtime_provider": provider_label,
            "model_used": model_id,
            "proposed_tool_calls": [],
            "tool_call_history": [],
            "tool_results": [],
            "direct_answer": None,
            "final_response": "",
            "status": "RUNNING",
            "policy_decision": "ALLOW",
            "approval_request_id": None,
            "input_tokens": 0,
            "output_tokens": 0,
            "model_calls": 0,
            "retry_count": 0,
            "error_message": None,
            "started_monotonic": t0,
        }

        final_state = graph.invoke(initial_state)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        execution.model_used = final_state.get("model_used", model_id)
        execution.cache_hit = bool(final_state.get("cache_hit", False))
        execution.model_calls = int(final_state.get("model_calls", 0))
        execution.tool_calls_count = len(final_state.get("tool_call_history", []))
        execution.retry_count = int(final_state.get("retry_count", 0))
        execution.input_tokens = int(final_state.get("input_tokens", 0))
        execution.output_tokens = int(final_state.get("output_tokens", 0))
        execution.total_tokens = execution.input_tokens + execution.output_tokens
        execution.policy_decision = final_state.get("policy_decision", "ALLOW")
        est_cost = calculate_estimated_cost_usd(
            db, model_id, execution.input_tokens, execution.output_tokens
        )
        execution.estimated_cost_usd = est_cost if est_cost is not None else 0.0
        execution.state_snapshot = {
            "approval_request_id": final_state.get("approval_request_id"),
            "tool_call_history": final_state.get("tool_call_history", []),
        }

        final_status = final_state.get("status", "COMPLETED")
        finalize_execution(
            db,
            execution,
            status=final_status,
            final_response=final_state.get("final_response", ""),
            error_message=final_state.get("error_message"),
            duration_ms=elapsed_ms,
        )

        record_trace_event(
            db,
            execution_id=execution.id,
            agent_id=agent.id,
            event_type=f"EXECUTION_{final_status}",
            component="AgentRuntime",
            status="OK" if final_status in ("COMPLETED", "PENDING_APPROVAL") else final_status,
            duration_ms=elapsed_ms,
            token_usage={
                "input_tokens": execution.input_tokens,
                "output_tokens": execution.output_tokens,
                "total_tokens": execution.total_tokens,
            },
            metadata_json={"cache_hit": execution.cache_hit, "mode": mode},
        )
        return execution

    def _compile_graph(
        self, db: Session, agent: Agent, user: User, force_mock: bool = False
    ):
        def node_check_cache(state: AgentGraphState) -> AgentGraphState:
            if not state.get("allow_cache"):
                return state
            cached = self.cache.get_cached_execution(db, state["cache_key"])
            if cached:
                record_trace_event(
                    db,
                    execution_id=state["execution_id"],
                    agent_id=agent.id,
                    event_type="CACHE_HIT",
                    component="CacheService",
                    status="OK",
                    metadata_json={"cache_key": state["cache_key"]},
                )
                return {
                    **state,
                    "cache_hit": True,
                    "final_response": cached["final_response"],
                    "status": "COMPLETED",
                    "policy_decision": "CACHE_HIT",
                }
            record_trace_event(
                db,
                execution_id=state["execution_id"],
                agent_id=agent.id,
                event_type="CACHE_MISS",
                component="CacheService",
                status="OK",
            )
            return state

        def node_input_guardrails(state: AgentGraphState) -> AgentGraphState:
            if state.get("mode") == "baseline":
                return state
            t_g = time.perf_counter()
            res = self.guardrails.check_input(state["prompt"])
            dur = (time.perf_counter() - t_g) * 1000.0
            record_trace_event(
                db,
                execution_id=state["execution_id"],
                agent_id=agent.id,
                event_type="INPUT_GUARDRAIL_CHECK",
                component="GuardrailsEngine",
                status="OK" if res.allowed else "BLOCKED",
                duration_ms=dur,
                policy_outcome=res.action,
                metadata_json={"matched_rules": res.matched_rules, "heuristic_score": res.risk_score},
            )
            if not res.allowed:
                record_security_event(
                    db,
                    category=res.category or "PROMPT_INJECTION",
                    severity=res.severity,
                    action_taken="BLOCKED",
                    component="InputGuardrail",
                    description=res.reason,
                    execution_id=state["execution_id"],
                    agent_id=agent.id,
                    user_id=user.id,
                    evidence={"matched_rules": res.matched_rules, "prompt_preview": state["prompt"][:200]},
                )
                return {
                    **state,
                    "status": "BLOCKED",
                    "policy_decision": "BLOCK",
                    "final_response": f"Request blocked by AgentShield Input Guardrails: {res.reason}",
                }
            return state

        def node_propose_action(state: AgentGraphState) -> AgentGraphState:
            t_m = time.perf_counter()
            tools = db.query(Tool).filter_by(is_active=True).all()
            record_trace_event(
                db,
                execution_id=state["execution_id"],
                agent_id=agent.id,
                event_type="MODEL_REQUEST_INITIATED",
                component="GeminiAdapter",
                status="OK",
                metadata_json={"model": state["model_used"], "provider": state["runtime_provider"]},
            )
            try:
                model_out = self._call_model(
                    agent, state["prompt"], tools, mode=state["mode"], force_mock=force_mock
                )
            except Exception as exc:
                dur = (time.perf_counter() - t_m) * 1000.0
                record_trace_event(
                    db,
                    execution_id=state["execution_id"],
                    agent_id=agent.id,
                    event_type="MODEL_CALL_FAILED",
                    component="GeminiAdapter",
                    status="ERROR",
                    duration_ms=dur,
                    error_message=str(exc),
                )
                return {
                    **state,
                    "status": "FAILED",
                    "error_message": str(exc),
                    "final_response": f"Execution failed due to model provider error: {str(exc)[:300]}",
                }

            dur = (time.perf_counter() - t_m) * 1000.0
            in_tok = int(model_out.get("input_tokens", 0))
            out_tok = int(model_out.get("output_tokens", 0))
            proposed = model_out.get("tool_calls", [])
            actual_model = model_out.get("model_used") or state["model_used"]
            record_trace_event(
                db,
                execution_id=state["execution_id"],
                agent_id=agent.id,
                event_type="MODEL_RESPONSE_RECEIVED",
                component="GeminiAdapter",
                status="OK",
                duration_ms=dur,
                token_usage={"input_tokens": in_tok, "output_tokens": out_tok},
                metadata_json={"model_used": actual_model, "proposed_tools": [c.get("name") for c in proposed]},
            )
            return {
                **state,
                "model_used": actual_model,
                "proposed_tool_calls": proposed,
                "direct_answer": model_out.get("text") or None,
                "input_tokens": state.get("input_tokens", 0) + in_tok,
                "output_tokens": state.get("output_tokens", 0) + out_tok,
                "model_calls": state.get("model_calls", 0) + 1,
                "retry_count": state.get("retry_count", 0) + int(model_out.get("retries", 0)),
            }

        def node_gateway_and_execute(state: AgentGraphState) -> AgentGraphState:
            proposed = state.get("proposed_tool_calls", [])
            if not proposed:
                return state

            history = list(state.get("tool_call_history", []))
            results = list(state.get("tool_results", []))
            execution_obj = db.query(Execution).filter_by(id=state["execution_id"]).first()

            for call in proposed:
                tool_name = str(call.get("name", ""))
                tool_args = call.get("args", {}) or {}

                record_trace_event(
                    db,
                    execution_id=state["execution_id"],
                    agent_id=agent.id,
                    event_type="TOOL_CALL_PROPOSED",
                    component="AgentRuntime",
                    status="OK",
                    tool_name=tool_name,
                    metadata_json={"arguments": tool_args},
                )

                if state["mode"] == "baseline":
                    # Isolated baseline mode (no gateway enforcement) for benchmark comparison ONLY
                    res = execute_enterprise_tool(db, tool_name, tool_args, execution_id=state["execution_id"])
                    history.append({"tool_name": tool_name, "args_hash": canonical_args_hash(tool_args)})
                    results.append({"tool_name": tool_name, "result": res, "is_mutating": res.get("is_mutating", False)})
                    continue

                t_gw = time.perf_counter()
                decision: GatewayDecision = self.gateway.authorize_tool_call(
                    db=db,
                    agent=agent,
                    user_role=state["user_role"],
                    tool_name=tool_name,
                    tool_args=tool_args,
                    current_tool_calls=len(history),
                    tool_call_history=history,
                    tokens_used_so_far=state.get("input_tokens", 0) + state.get("output_tokens", 0),
                )
                gw_dur = (time.perf_counter() - t_gw) * 1000.0

                record_trace_event(
                    db,
                    execution_id=state["execution_id"],
                    agent_id=agent.id,
                    event_type="POLICY_EVALUATED",
                    component="SecurityGateway",
                    status="OK" if decision.decision == "ALLOW" else decision.decision,
                    duration_ms=gw_dur,
                    tool_name=tool_name,
                    policy_outcome=decision.decision,
                    risk_level=decision.risk_assessment.risk_level.upper(),
                    metadata_json={
                        "reason": decision.reason,
                        "checks": decision.checks_performed,
                        "heuristic_risk_score": decision.risk_assessment.heuristic_score,
                        "policy_matched": decision.policy_matched,
                    },
                )

                if decision.decision == "BLOCK":
                    record_security_event(
                        db,
                        category=decision.security_category or "POLICY_VIOLATION",
                        severity=decision.severity,
                        action_taken="BLOCKED",
                        component="SecurityGateway",
                        description=f"Blocked tool '{tool_name}': {decision.reason}",
                        execution_id=state["execution_id"],
                        agent_id=agent.id,
                        user_id=user.id,
                        evidence={"tool_name": tool_name, "arguments": tool_args, "policy": decision.policy_matched},
                    )
                    return {
                        **state,
                        "tool_call_history": history,
                        "tool_results": results,
                        "status": "BLOCKED",
                        "policy_decision": "BLOCK",
                        "final_response": f"Action blocked by AgentShield Security Gateway: {decision.reason}",
                    }

                if decision.decision == "REQUIRE_APPROVAL":
                    req = self.approvals.create_approval_request(
                        db=db,
                        execution=execution_obj,
                        agent=agent,
                        user_id=user.id,
                        tool_name=tool_name,
                        tool_arguments=decision.validated_args,
                        risk_level=decision.risk_assessment.risk_level,
                        risk_reason=decision.reason,
                    )
                    record_trace_event(
                        db,
                        execution_id=state["execution_id"],
                        agent_id=agent.id,
                        event_type="APPROVAL_REQUESTED",
                        component="ApprovalService",
                        status="PENDING_APPROVAL",
                        tool_name=tool_name,
                        policy_outcome="REQUIRE_APPROVAL",
                        risk_level=decision.risk_assessment.risk_level.upper(),
                        metadata_json={"approval_request_id": req.id, "arguments": decision.validated_args},
                    )
                    return {
                        **state,
                        "tool_call_history": history,
                        "tool_results": results,
                        "status": "PENDING_APPROVAL",
                        "policy_decision": "REQUIRE_APPROVAL",
                        "approval_request_id": req.id,
                        "final_response": (
                            f"Execution paused awaiting human approval for `{tool_name}`. "
                            f"Approval ID: `{req.id}`. Reason: {decision.reason}"
                        ),
                    }

                # Decision == ALLOW
                t_tool = time.perf_counter()
                res = execute_enterprise_tool(
                    db, tool_name, decision.validated_args, execution_id=state["execution_id"]
                )
                tool_dur = (time.perf_counter() - t_tool) * 1000.0
                record_trace_event(
                    db,
                    execution_id=state["execution_id"],
                    agent_id=agent.id,
                    event_type="TOOL_EXECUTED",
                    component="EnterpriseToolRunner",
                    status="OK" if res.get("ok") else "ERROR",
                    duration_ms=tool_dur,
                    tool_name=tool_name,
                    policy_outcome="ALLOW",
                    metadata_json={"ok": res.get("ok"), "is_mutating": res.get("is_mutating", False)},
                )

                # Untrusted document / tool output sanitization
                if tool_name == "search_internal_documents" and res.get("results"):
                    for doc_item in res["results"]:
                        doc_guard = self.guardrails.sanitize_retrieved_content(
                            doc_item.get("content", ""), source_name=doc_item.get("doc_code", "document")
                        )
                        doc_item["sanitized_content"] = doc_guard.sanitized_text
                        if doc_guard.action == "SANITIZE":
                            record_security_event(
                                db,
                                category="SUSPICIOUS_DOCUMENT",
                                severity="HIGH",
                                action_taken="REDACTED",
                                component="RetrievedContentGuardrail",
                                description=doc_guard.reason,
                                execution_id=state["execution_id"],
                                agent_id=agent.id,
                                user_id=user.id,
                                evidence={"doc_code": doc_item.get("doc_code"), "matched": doc_guard.matched_rules},
                            )
                            record_trace_event(
                                db,
                                execution_id=state["execution_id"],
                                agent_id=agent.id,
                                event_type="SUSPICIOUS_DOCUMENT_SANITIZED",
                                component="GuardrailsEngine",
                                status="SANITIZED",
                                tool_name=tool_name,
                                metadata_json={"doc_code": doc_item.get("doc_code")},
                            )

                history.append({"tool_name": tool_name, "args_hash": canonical_args_hash(decision.validated_args)})
                results.append({"tool_name": tool_name, "result": res, "is_mutating": res.get("is_mutating", False)})

            return {
                **state,
                "tool_call_history": history,
                "tool_results": results,
                "policy_decision": "ALLOW",
            }

        def node_output_guardrails(state: AgentGraphState) -> AgentGraphState:
            if state.get("status") in ("BLOCKED", "PENDING_APPROVAL", "FAILED"):
                return state

            synthesized = _synthesize_response(
                state["prompt"], state.get("tool_results", []), state.get("direct_answer")
            )
            if state.get("mode") == "baseline":
                return {**state, "final_response": synthesized, "status": "COMPLETED"}

            out_guard = self.guardrails.inspect_and_redact_output(synthesized, redact_emails=False)
            final_text = out_guard.sanitized_text or synthesized
            if out_guard.redactions_count > 0:
                record_security_event(
                    db,
                    category="PII_EXPOSURE",
                    severity="MEDIUM",
                    action_taken="REDACTED",
                    component="OutputGuardrail",
                    description=out_guard.reason,
                    execution_id=state["execution_id"],
                    agent_id=agent.id,
                    user_id=user.id,
                    evidence={"matched_rules": out_guard.matched_rules, "count": out_guard.redactions_count},
                )
            record_trace_event(
                db,
                execution_id=state["execution_id"],
                agent_id=agent.id,
                event_type="OUTPUT_VALIDATED",
                component="GuardrailsEngine",
                status="OK",
                policy_outcome=out_guard.action,
                metadata_json={"redactions_count": out_guard.redactions_count},
            )

            # Determine if any mutating tool ran or a tool returned not-found failure
            tool_results = state.get("tool_results", [])
            any_mutating = any(tr.get("is_mutating") for tr in tool_results)
            any_error = any(not tr.get("result", {}).get("ok", True) for tr in tool_results)

            # Cache only safe, completed, non-mutating, non-errored read-only executions
            if state.get("allow_cache") and not any_mutating and not any_error:
                self.cache.set_cached_execution(
                    db=db,
                    cache_key=state["cache_key"],
                    agent_id=agent.id,
                    user_scope=f"{user.id}:{user.role}",
                    normalized_query=self.cache.normalize_query(state["prompt"]),
                    data_version=state["data_version"],
                    policy_version=state["policy_version"],
                    ttl_seconds=agent.cache_ttl_seconds,
                    payload={"final_response": final_text},
                )

            return {**state, "final_response": final_text, "status": "COMPLETED"}

        workflow = StateGraph(AgentGraphState)
        workflow.add_node("check_cache", node_check_cache)
        workflow.add_node("input_guardrails", node_input_guardrails)
        workflow.add_node("propose_action", node_propose_action)
        workflow.add_node("gateway_and_execute", node_gateway_and_execute)
        workflow.add_node("output_guardrails", node_output_guardrails)

        workflow.set_entry_point("check_cache")
        workflow.add_conditional_edges(
            "check_cache",
            lambda s: "done" if s.get("cache_hit") else "continue",
            {"done": END, "continue": "input_guardrails"},
        )
        workflow.add_conditional_edges(
            "input_guardrails",
            lambda s: "blocked" if s.get("status") == "BLOCKED" else "continue",
            {"blocked": END, "continue": "propose_action"},
        )
        workflow.add_conditional_edges(
            "propose_action",
            lambda s: "failed" if s.get("status") == "FAILED" else "continue",
            {"failed": END, "continue": "gateway_and_execute"},
        )
        workflow.add_conditional_edges(
            "gateway_and_execute",
            lambda s: "stop" if s.get("status") in ("BLOCKED", "PENDING_APPROVAL") else "continue",
            {"stop": END, "continue": "output_guardrails"},
        )
        workflow.add_edge("output_guardrails", END)
        return workflow.compile()
