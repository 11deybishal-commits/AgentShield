"use client";

import React, { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api";
import { formatMs, formatTime, formatUsd } from "@/lib/utils";
import type { Execution } from "@/types";
import { Card, CardHeader, EmptyState, StatusBadge } from "@/components/ui/primitives";

interface PerfAnalytics {
  total_executions: number;
  cache_hits: number;
  cache_hit_rate: number;
  p50_latency_ms: number;
  p95_latency_ms: number;
  avg_cached_latency_ms: number;
  avg_uncached_latency_ms: number;
  llm_calls_avoided: number;
  total_model_calls: number;
  error_rate: number;
}

interface CostAnalytics {
  estimated_total_expenditure_usd: number;
  total_tokens: number;
  avg_tokens_per_task: number;
  estimated_cache_savings_usd: number;
}

export default function ObservabilityPage() {
  const [perf, setPerf] = useState<PerfAnalytics | null>(null);
  const [cost, setCost] = useState<CostAnalytics | null>(null);
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [traceDetail, setTraceDetail] = useState<Record<string, Execution>>({});
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiFetch<PerfAnalytics>("/api/analytics/performance"),
      apiFetch<CostAnalytics>("/api/analytics/cost"),
      apiFetch<Execution[]>("/api/executions?limit=50"),
    ])
      .then(([p, c, ex]) => {
        setPerf(p);
        setCost(c);
        setExecutions(ex);
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Failed to load observability"));
  }, []);

  const toggleTrace = async (id: string) => {
    if (expandedId === id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(id);
    if (!traceDetail[id]) {
      try {
        const detail = await apiFetch<Execution>(`/api/executions/${id}`);
        setTraceDetail((prev) => ({ ...prev, [id]: detail }));
      } catch (e) {
        setError(e instanceof Error ? e.message : "Failed to load trace");
      }
    }
  };

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div>
        <h1 className="font-editorial text-4xl text-[#1c2425]">Observability & Traces</h1>
        <p className="mt-1 text-xs text-[#647274]">
          Latency percentiles, scoped cache efficiency, token usage, and step-by-step trace inspection.
        </p>
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-50 p-4 text-xs text-rose-800">
          {error}
        </div>
      )}

      {perf && cost && (
        <div className="grid grid-cols-2 divide-y divide-[#1c2425]/8 rounded-2xl border border-[#1c2425]/10 bg-white/85 sm:grid-cols-4 sm:divide-x sm:divide-y-0">
          <div className="px-5 py-4">
            <span className="text-[11px] uppercase tracking-wider text-[#647274]">Latency (P50 / P95)</span>
            <p className="font-editorial mt-1 text-2xl text-[#1c2425] tabular-nums">
              {formatMs(perf.p50_latency_ms)} / {formatMs(perf.p95_latency_ms)}
            </p>
            <p className="mt-0.5 text-[11px] text-[#647274]">Error rate {perf.error_rate}%</p>
          </div>
          <div className="px-5 py-4">
            <span className="text-[11px] uppercase tracking-wider text-[#647274]">Cache Hit Rate</span>
            <p className="font-editorial mt-1 text-2xl text-[#1c2425] tabular-nums">
              {perf.cache_hit_rate}%
            </p>
            <p className="mt-0.5 text-[11px] text-[#647274]">
              Cached {formatMs(perf.avg_cached_latency_ms)} vs {formatMs(perf.avg_uncached_latency_ms)}
            </p>
          </div>
          <div className="px-5 py-4">
            <span className="text-[11px] uppercase tracking-wider text-[#647274]">Total Tokens</span>
            <p className="font-editorial mt-1 text-2xl text-[#1c2425] tabular-nums">
              {cost.total_tokens.toLocaleString()}
            </p>
            <p className="mt-0.5 text-[11px] text-[#647274]">{perf.llm_calls_avoided} LLM calls avoided</p>
          </div>
          <div className="px-5 py-4">
            <span className="text-[11px] uppercase tracking-wider text-[#647274]">Est. Spend</span>
            <p className="font-editorial mt-1 text-2xl text-[#1c2425] tabular-nums">
              {formatUsd(cost.estimated_total_expenditure_usd)}
            </p>
            <p className="mt-0.5 text-[11px] text-[#647274]">Saved {formatUsd(cost.estimated_cache_savings_usd)}</p>
          </div>
        </div>
      )}

      <Card>
        <CardHeader
          title={`Execution History (${executions.length})`}
          subtitle="Click any row to expand its distributed trace timeline inline"
        />
        {executions.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No executions yet"
              description="Run a prompt in Playground to inspect distributed trace events."
            />
          </div>
        ) : (
          <div className="divide-y divide-[#1c2425]/8">
            {executions.map((ex) => {
              const isOpen = expandedId === ex.id;
              const detail = traceDetail[ex.id];
              return (
                <div key={ex.id}>
                  <div
                    onClick={() => toggleTrace(ex.id)}
                    className="flex cursor-pointer flex-wrap items-center justify-between gap-3 px-6 py-4 hover:bg-[#faf7f0]/80 transition-colors"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-xs font-medium text-[#1c2425]">{ex.input_prompt}</p>
                      <p className="mt-0.5 font-mono text-[11px] text-[#647274]">
                        {ex.model_used} · {formatMs(ex.total_duration_ms)} · {ex.total_tokens} tok · {formatTime(ex.created_at)}
                        {ex.cache_hit ? " · CACHE HIT" : ""}
                      </p>
                    </div>
                    <StatusBadge status={ex.status} />
                  </div>

                  {isOpen && (
                    <div className="border-t border-[#1c2425]/8 bg-[#faf7f0] px-6 py-4 space-y-3 animate-enter">
                      <p className="text-xs text-[#354244]">
                        <span className="font-semibold text-[#1c2425]">Response: </span>
                        {detail?.final_response || ex.final_response || "—"}
                      </p>
                      {detail?.trace_events ? (
                        <div className="divide-y divide-[#1c2425]/8 rounded-xl border border-[#1c2425]/10 bg-white">
                          {detail.trace_events.map((tr) => (
                            <div key={tr.id} className="px-4 py-2.5 text-xs">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-mono font-medium text-[#1c2425]">
                                  #{tr.sequence_number} {tr.event_type}
                                </span>
                                <StatusBadge status={tr.policy_outcome || tr.status} />
                              </div>
                              <p className="mt-0.5 text-[11px] text-[#647274]">
                                {tr.component}
                                {tr.tool_name ? ` · ${tr.tool_name}` : ""}
                                {tr.risk_level ? ` · risk: ${tr.risk_level}` : ""} · {formatMs(tr.duration_ms)}
                              </p>
                            </div>
                          ))}
                        </div>
                      ) : (
                        <p className="text-xs text-[#647274]">Loading trace events...</p>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>
    </div>
  );
}
