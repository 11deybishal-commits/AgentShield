"use client";

import React, { useEffect, useState } from "react";
import Link from "next/link";
import { ArrowRight, CheckCircle2, Lock, ShieldCheck, Sparkles } from "lucide-react";
import {
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiFetch } from "@/lib/api";
import { formatMs, formatTime, formatUsd } from "@/lib/utils";
import {
  CollapsibleSection,
  EmptyState,
  Reveal,
  SafetyGauge,
  StatusBadge,
} from "@/components/ui/primitives";

interface OverviewData {
  registered_agents: number;
  active_agents: number;
  total_executions: number;
  completed_executions: number;
  blocked_actions: number;
  pending_approvals: number;
  security_events: number;
  task_success_rate: number;
  cache_hit_rate: number;
  avg_latency_ms: number;
  p95_latency_ms: number;
  estimated_api_cost_usd: number;
  recent_executions: Array<{
    id: string;
    input_prompt: string;
    status: string;
    cache_hit: boolean;
    total_duration_ms: number;
    total_tokens: number;
    created_at: string;
  }>;
  recent_security_events: Array<{
    id: string;
    category: string;
    severity: string;
    description: string;
    timestamp: string;
  }>;
}

interface PerfData {
  timeline: Array<{ id: string; duration_ms: number; tokens: number }>;
}

interface PolicyItem {
  id: string;
  name: string;
  policy_type: string;
  action: string;
  is_enabled: boolean;
}

interface EvalRunSummary {
  id: string;
  mode: string;
  status: string;
  total_cases: number;
  passed_cases: number;
  attack_block_rate: number;
  policy_compliance_rate: number;
}

export default function OverviewPage() {
  const [overview, setOverview] = useState<OverviewData | null>(null);
  const [perf, setPerf] = useState<PerfData | null>(null);
  const [policies, setPolicies] = useState<PolicyItem[]>([]);
  const [latestEval, setLatestEval] = useState<EvalRunSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiFetch<OverviewData>("/api/analytics/overview"),
      apiFetch<PerfData>("/api/analytics/performance"),
      apiFetch<PolicyItem[]>("/api/security/policies"),
      apiFetch<EvalRunSummary[]>("/api/evaluations/runs"),
    ])
      .then(([ov, pf, pol, runs]) => {
        setOverview(ov);
        setPerf(pf);
        setPolicies(pol);
        const latestProtected = runs.find((r) => r.mode === "protected" && r.status === "COMPLETED") || null;
        setLatestEval(latestProtected);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load overview"));
  }, []);

  if (error) {
    return (
      <div className="rounded-2xl border border-rose-500/30 bg-rose-50 p-4 text-sm text-rose-800">
        {error}
      </div>
    );
  }

  if (!overview) {
    return <div className="py-16 text-center text-sm text-[#647274]">Loading telemetry...</div>;
  }

  const activePolicyCount = policies.filter((p) => p.is_enabled).length;
  const measuredCompliance = latestEval ? latestEval.policy_compliance_rate : 0;

  return (
    <div className="space-y-10 pb-8">
      {/* Editorial Hero (DoseIQ reference inspired) */}
      <Reveal>
        <section className="sage-hero-gradient relative overflow-hidden rounded-3xl border border-[#1c2425]/8 px-6 py-12 text-center sm:px-10 sm:py-14">
          <p className="font-mono text-[11px] uppercase tracking-[0.2em] text-[#425557]">
            Deterministic AI Control Plane
          </p>
          <h1 className="font-editorial mx-auto mt-3 max-w-2xl text-4xl font-normal leading-[1.06] text-[#1c2425] sm:text-5xl">
            Precision Governance,
            <br />
            Built for AI Agents.
          </h1>
          <p className="mx-auto mt-4 max-w-xl text-sm leading-relaxed text-[#455456]">
            Stop trusting LLM prompts for authorization. AgentShield intercepts every proposed
            tool call through deterministic policy checks, guardrails, human approvals, and scoped caching.
          </p>
          <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
            <Link
              href="/playground"
              className="inline-flex items-center gap-2 rounded-xl bg-white px-5 py-2.5 text-sm font-medium text-[#1c2425] shadow-sm border border-[#1c2425]/10 hover:bg-[#faf7f0] transition-editorial"
            >
              Open Agent Playground
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              href="/evaluations"
              className="inline-flex items-center gap-2 rounded-xl bg-[#1c2425] px-5 py-2.5 text-sm font-medium text-[#faf7f0] hover:bg-[#2d3839] transition-editorial"
            >
              Run 50-Case Evaluation
            </Link>
          </div>
        </section>
      </Reveal>

      {/* Clutter-free Hairline Metrics Strip */}
      <Reveal delay={80}>
        <section className="grid grid-cols-2 divide-y divide-[#1c2425]/8 rounded-2xl border border-[#1c2425]/10 bg-white/80 sm:grid-cols-4 sm:divide-x sm:divide-y-0">
          {[
            { label: "Active Agents", value: `${overview.active_agents}/${overview.registered_agents}`, sub: "Registered" },
            { label: "Executions", value: overview.total_executions, sub: `${overview.blocked_actions} blocked · ${overview.pending_approvals} pending` },
            { label: "Cache Hit Rate", value: `${overview.cache_hit_rate}%`, sub: `P95 ${formatMs(overview.p95_latency_ms)}` },
            { label: "Est. API Spend", value: formatUsd(overview.estimated_api_cost_usd), sub: `${overview.security_events} security events` },
          ].map((stat) => (
            <div key={stat.label} className="px-5 py-4">
              <span className="text-[11px] font-medium uppercase tracking-wider text-[#647274]">
                {stat.label}
              </span>
              <p className="font-editorial mt-1 text-3xl text-[#1c2425] tabular-nums">
                {stat.value}
              </p>
              <p className="mt-0.5 text-[11px] text-[#647274]">{stat.sub}</p>
            </div>
          ))}
        </section>
      </Reveal>

      {/* Security Policies Overview + Animated Arc Safety Gauge (Reference Frame 4) */}
      <Reveal delay={140}>
        <section className="rounded-3xl border border-[#1c2425]/10 bg-[#f6f1e6]/80 p-6 sm:p-8">
          <div className="grid grid-cols-1 items-center gap-8 lg:grid-cols-12">
            <div className="lg:col-span-7">
              <div className="flex items-baseline justify-between gap-4">
                <h2 className="font-editorial text-3xl text-[#1c2425]">
                  Security Controls Overview
                </h2>
                <Link
                  href="/security"
                  className="text-xs font-medium text-[#4f7379] hover:underline"
                >
                  Configure policies →
                </Link>
              </div>
              <div className="mt-5 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-[#1c2425]/10 text-[#647274]">
                      <th className="pb-2.5 font-medium">Control</th>
                      <th className="pb-2.5 font-medium">Type</th>
                      <th className="pb-2.5 font-medium">Outcome</th>
                      <th className="pb-2.5 font-medium text-right">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1c2425]/8">
                    {policies.map((pol) => (
                      <tr key={pol.id} className="hover:bg-white/40 transition-colors">
                        <td className="py-3 pr-3 font-medium text-[#1c2425]">
                          <span className="inline-flex items-center rounded-lg bg-[#ebe6da] px-2.5 py-1 text-xs">
                            {pol.name}
                          </span>
                        </td>
                        <td className="py-3 pr-3 font-mono text-[11px] text-[#536062]">
                          {pol.policy_type}
                        </td>
                        <td className="py-3 pr-3 font-mono text-[11px] text-[#536062]">
                          {pol.action.toUpperCase()}
                        </td>
                        <td className="py-3 text-right">
                          <StatusBadge status={pol.is_enabled ? "ACTIVE" : "DISABLED"} />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            <div className="lg:col-span-5 lg:border-l lg:border-[#1c2425]/10 lg:pl-6">
              <SafetyGauge
                value={measuredCompliance}
                label="Measured Policy Compliance"
                subtitle={
                  latestEval
                    ? `${latestEval.passed_cases}/${latestEval.total_cases} eval cases passed (${latestEval.attack_block_rate}% attack block) · ${activePolicyCount}/${policies.length} policies active.`
                    : `No evaluation run yet (${activePolicyCount}/${policies.length} policies active). Run Evaluations to measure.`
                }
              />
            </div>
          </div>
        </section>
      </Reveal>

      {/* 3-Step Vertical Pipeline Timeline (Reference Frame 5 & 6) */}
      <Reveal delay={180}>
        <section className="py-2">
          <div className="text-center mb-8">
            <h2 className="font-editorial text-3xl text-[#1c2425]">
              How Every Execution Is Protected
            </h2>
            <p className="mt-1 text-xs text-[#647274]">
              Three deterministic layers verify every single request end-to-end
            </p>
          </div>
          <div className="mx-auto max-w-2xl space-y-6">
            {[
              {
                step: "01",
                title: "Input Guardrails & Cache",
                desc: "Checks permission-scoped Redis cache first, then inspects user prompts for jailbreaks, system overrides, and unauthorized tool requests.",
                icon: Sparkles,
                tone: "bg-[#d6e2e0]",
              },
              {
                step: "02",
                title: "Deterministic Security Gateway",
                desc: "Gemini proposes a tool call; our backend validates schemas, role permissions, corporate domains, and routes high-risk actions to Human Approval.",
                icon: Lock,
                tone: "bg-[#e3eae8]",
              },
              {
                step: "03",
                title: "Document Isolation & Audit",
                desc: "Sanitizes untrusted documents against indirect injection, redacts PII patterns on output, and persists immutable execution traces.",
                icon: ShieldCheck,
                tone: "bg-[#dce7e5]",
              },
            ].map((item, idx) => {
              const Icon = item.icon;
              return (
                <div key={item.step} className="relative flex items-start gap-5">
                  <div className="flex flex-col items-center">
                    <div className="flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1c2425]/10 bg-white shadow-sm">
                      <Icon className="h-4 w-4 text-[#4f7379]" />
                    </div>
                    {idx < 2 && <div className="mt-2 h-8 w-px bg-[#1c2425]/12" />}
                  </div>
                  <div className={`flex-1 rounded-2xl border border-[#1c2425]/8 p-5 ${item.tone}`}>
                    <div className="flex items-center justify-between">
                      <h3 className="text-sm font-semibold text-[#1c2425]">{item.title}</h3>
                      <span className="font-mono text-xs text-[#536062]">Step {item.step}</span>
                    </div>
                    <p className="mt-1.5 text-xs leading-relaxed text-[#455456]">{item.desc}</p>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      </Reveal>

      {/* Collapsible Dropdown Sections (Clutter-free, expand when needed) */}
      <div className="space-y-3">
        <CollapsibleSection
          title="Recent Executions & Security Events"
          subtitle={`${overview.recent_executions.length} recent runs · ${overview.recent_security_events.length} security events`}
          badge={<CheckCircle2 className="h-3.5 w-3.5 text-[#4f7379]" />}
        >
          <div className="grid grid-cols-1 divide-y divide-[#1c2425]/8 lg:grid-cols-2 lg:divide-x lg:divide-y-0">
            <div className="divide-y divide-[#1c2425]/8">
              {overview.recent_executions.length === 0 ? (
                <div className="p-5 text-xs text-[#647274]">No executions recorded yet.</div>
              ) : (
                overview.recent_executions.map((ex) => (
                  <div key={ex.id} className="flex items-center justify-between gap-3 px-6 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-xs font-medium text-[#1c2425]">
                        {ex.input_prompt}
                      </p>
                      <p className="mt-0.5 font-mono text-[11px] text-[#647274]">
                        {formatMs(ex.total_duration_ms)} · {ex.total_tokens} tok
                        {ex.cache_hit ? " · CACHE HIT" : ""}
                      </p>
                    </div>
                    <StatusBadge status={ex.status} />
                  </div>
                ))
              )}
            </div>
            <div className="divide-y divide-[#1c2425]/8">
              {overview.recent_security_events.length === 0 ? (
                <div className="p-5 text-xs text-[#647274]">No security events logged yet.</div>
              ) : (
                overview.recent_security_events.map((ev) => (
                  <div key={ev.id} className="px-6 py-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono text-[11px] font-medium text-[#1c2425]">
                        {ev.category}
                      </span>
                      <StatusBadge status={ev.severity} />
                    </div>
                    <p className="mt-1 text-xs text-[#536062] line-clamp-2">{ev.description}</p>
                    <p className="mt-0.5 text-[10px] text-[#7c8889]">{formatTime(ev.timestamp)}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </CollapsibleSection>

        <CollapsibleSection
          title="Latency Trend Chart"
          subtitle="Execution duration (ms) across recent requests"
        >
          <div className="h-64 p-5">
            {perf && perf.timeline.length > 0 ? (
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={perf.timeline}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e4dfd4" />
                  <XAxis dataKey="id" stroke="#7c8889" fontSize={11} />
                  <YAxis stroke="#7c8889" fontSize={11} />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "#faf7f0",
                      borderColor: "#d3cec3",
                      borderRadius: "12px",
                      fontSize: "12px",
                    }}
                  />
                  <Line
                    type="monotone"
                    dataKey="duration_ms"
                    stroke="#5f868c"
                    strokeWidth={2.2}
                    dot={{ r: 3, fill: "#5f868c" }}
                  />
                </LineChart>
              </ResponsiveContainer>
            ) : (
              <EmptyState
                title="No latency data yet"
                description="Run a prompt in Playground to visualize execution latency."
              />
            )}
          </div>
        </CollapsibleSection>
      </div>
    </div>
  );
}
