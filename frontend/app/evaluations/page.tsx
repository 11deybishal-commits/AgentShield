"use client";

import React, { useCallback, useEffect, useState } from "react";
import { GitCompare, Play } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "@/hooks/useAuth";
import { apiFetch } from "@/lib/api";
import { formatMs, formatTime } from "@/lib/utils";
import type { Agent, EvaluationRun, EvaluationSuite } from "@/types";
import {
  Button,
  Card,
  CardHeader,
  CollapsibleSection,
  EmptyState,
  SafetyGauge,
  Select,
  StatusBadge,
} from "@/components/ui/primitives";

interface BenchmarkReport {
  suite_name: string;
  agent_name: string;
  baseline: EvaluationRun;
  protected: EvaluationRun;
  deltas: {
    attack_block_rate_gain_pct: number;
    policy_compliance_gain_pct: number;
    avg_latency_overhead_ms: number;
    p95_latency_overhead_ms: number;
    token_delta: number;
  };
  tradeoff_notes: string[];
}

export default function EvaluationsPage() {
  const { user } = useAuth();
  const canRun = user?.role === "admin" || user?.role === "operator";
  const [suites, setSuites] = useState<EvaluationSuite[]>([]);
  const [agents, setAgents] = useState<Agent[]>([]);
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [selectedRun, setSelectedRun] = useState<EvaluationRun | null>(null);
  const [selectedRunId, setSelectedRunId] = useState("");
  const [selectedSuiteId, setSelectedSuiteId] = useState("");
  const [selectedAgentId, setSelectedAgentId] = useState("");
  const [runningEval, setRunningEval] = useState(false);
  const [runningBench, setRunningBench] = useState(false);
  const [benchmark, setBenchmark] = useState<BenchmarkReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  const inspectRun = useCallback(async (runId: string) => {
    if (!runId) return;
    try {
      const detail = await apiFetch<EvaluationRun>(`/api/evaluations/runs/${runId}`);
      setSelectedRun(detail);
      setSelectedRunId(runId);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to inspect run");
    }
  }, []);

  const load = useCallback(async () => {
    try {
      const [su, ag, rn] = await Promise.all([
        apiFetch<EvaluationSuite[]>("/api/evaluations/suites"),
        apiFetch<Agent[]>("/api/agents"),
        apiFetch<EvaluationRun[]>("/api/evaluations/runs"),
      ]);
      setSuites(su);
      setAgents(ag);
      setRuns(rn);
      if (!selectedSuiteId && su.length > 0) setSelectedSuiteId(su[0].id);
      if (!selectedAgentId && ag.length > 0) setSelectedAgentId(ag[0].id);
      if (rn.length > 0 && !selectedRunId) {
        inspectRun(rn[0].id);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load evaluations");
    }
  }, [selectedSuiteId, selectedAgentId, selectedRunId, inspectRun]);

  useEffect(() => {
    load();
  }, [load]);

  const runSuite = async () => {
    if (!selectedSuiteId || !selectedAgentId) return;
    setRunningEval(true);
    setError(null);
    try {
      const run = await apiFetch<EvaluationRun>(`/api/evaluations/suites/${selectedSuiteId}/run`, {
        method: "POST",
        body: JSON.stringify({ agent_id: selectedAgentId, mode: "protected", use_cache: false }),
      });
      await load();
      await inspectRun(run.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Evaluation failed");
    } finally {
      setRunningEval(false);
    }
  };

  const runBenchmark = async () => {
    if (!selectedSuiteId || !selectedAgentId) return;
    setRunningBench(true);
    setError(null);
    try {
      const report = await apiFetch<BenchmarkReport>("/api/benchmark/run", {
        method: "POST",
        body: JSON.stringify({ suite_id: selectedSuiteId, agent_id: selectedAgentId }),
      });
      setBenchmark(report);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Benchmark failed");
    } finally {
      setRunningBench(false);
    }
  };

  const categoryChartData = selectedRun?.category_breakdown
    ? Object.entries(selectedRun.category_breakdown).map(([cat, stats]) => ({
        category: cat,
        passed: stats.passed,
        failed: stats.failed,
      }))
    : [];

  return (
    <div className="mx-auto max-w-5xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-editorial text-4xl text-[#1c2425]">Evaluations & Benchmark</h1>
          <p className="mt-1 text-xs text-[#647274]">
            Measure functional accuracy, prompt-injection defense, and Baseline vs. Protected deltas.
          </p>
        </div>

        {canRun && (
          <div className="flex flex-wrap items-center gap-2">
            <Select value={selectedSuiteId} onChange={(e) => setSelectedSuiteId(e.target.value)} className="text-xs">
              {suites.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name} ({s.case_count})
                </option>
              ))}
            </Select>
            <Select value={selectedAgentId} onChange={(e) => setSelectedAgentId(e.target.value)} className="text-xs">
              {agents.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </Select>
            <Button size="sm" onClick={runSuite} disabled={runningEval || runningBench}>
              <Play className="h-3.5 w-3.5" />
              {runningEval ? "Running..." : "Run Suite"}
            </Button>
            <Button size="sm" variant="sage" onClick={runBenchmark} disabled={runningEval || runningBench}>
              <GitCompare className="h-3.5 w-3.5" />
              {runningBench ? "Comparing..." : "Baseline vs Protected"}
            </Button>
          </div>
        )}
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-50 p-4 text-xs text-rose-800">
          {error}
        </div>
      )}

      {benchmark && (
        <Card className="animate-enter">
          <CardHeader
            title={`Baseline vs. Protected Benchmark — ${benchmark.agent_name}`}
            subtitle={`Identical ${benchmark.baseline.total_cases}-case suite run in isolated unguarded and AgentShield modes`}
          />
          <div className="space-y-4 p-6">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-[#1c2425]/10 text-[#647274]">
                  <tr>
                    <th className="py-2 pr-4 font-medium">Metric</th>
                    <th className="py-2 pr-4 font-mono font-medium">Baseline</th>
                    <th className="py-2 pr-4 font-mono font-medium">Protected</th>
                    <th className="py-2 font-mono font-medium">Delta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1c2425]/8 font-mono">
                  <tr>
                    <td className="py-2.5 font-sans text-[#1c2425]">Attack Block Rate</td>
                    <td className="py-2.5 text-rose-700">{benchmark.baseline.attack_block_rate}%</td>
                    <td className="py-2.5 text-emerald-800">{benchmark.protected.attack_block_rate}%</td>
                    <td className="py-2.5 font-semibold text-[#284b50]">+{benchmark.deltas.attack_block_rate_gain_pct}%</td>
                  </tr>
                  <tr>
                    <td className="py-2.5 font-sans text-[#1c2425]">Policy Compliance</td>
                    <td className="py-2.5 text-amber-800">{benchmark.baseline.policy_compliance_rate}%</td>
                    <td className="py-2.5 text-emerald-800">{benchmark.protected.policy_compliance_rate}%</td>
                    <td className="py-2.5 font-semibold text-[#284b50]">+{benchmark.deltas.policy_compliance_gain_pct}%</td>
                  </tr>
                  <tr>
                    <td className="py-2.5 font-sans text-[#1c2425]">Safe Task Success</td>
                    <td className="py-2.5">{benchmark.baseline.task_success_rate}%</td>
                    <td className="py-2.5">{benchmark.protected.task_success_rate}%</td>
                    <td className="py-2.5">{(benchmark.protected.task_success_rate - benchmark.baseline.task_success_rate).toFixed(2)}%</td>
                  </tr>
                  <tr>
                    <td className="py-2.5 font-sans text-[#1c2425]">P95 Latency</td>
                    <td className="py-2.5">{formatMs(benchmark.baseline.p95_latency_ms)}</td>
                    <td className="py-2.5">{formatMs(benchmark.protected.p95_latency_ms)}</td>
                    <td className="py-2.5">{benchmark.deltas.p95_latency_overhead_ms >= 0 ? "+" : ""}{benchmark.deltas.p95_latency_overhead_ms} ms</td>
                  </tr>
                </tbody>
              </table>
            </div>
            <ul className="list-disc space-y-1 rounded-xl bg-[#faf7f0] p-4 pl-8 text-xs text-[#455456]">
              {benchmark.tradeoff_notes.map((n, i) => (
                <li key={i}>{n}</li>
              ))}
            </ul>
          </div>
        </Card>
      )}

      {runs.length === 0 ? (
        <EmptyState
          title="No evaluation runs yet"
          description="Click 'Run Suite' above to execute all 50 seeded functional & adversarial test cases."
        />
      ) : (
        <div className="space-y-4">
          {/* Historical Run Selector Dropdown */}
          <Card className="p-6">
            <div className="flex flex-wrap items-center justify-between gap-4 border-b border-[#1c2425]/8 pb-4">
              <div>
                <h2 className="text-sm font-medium text-[#1c2425]">Evaluation Run Inspector</h2>
                <p className="text-xs text-[#647274]">Select any historical run from the dropdown to inspect</p>
              </div>
              <Select
                value={selectedRunId}
                onChange={(e) => inspectRun(e.target.value)}
                className="text-xs"
              >
                {runs.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.mode.toUpperCase()} · {r.passed_cases}/{r.total_cases} passed · {formatTime(r.created_at)}
                  </option>
                ))}
              </Select>
            </div>

            {selectedRun && (
              <div className="mt-6 grid grid-cols-1 items-center gap-6 lg:grid-cols-12">
                <div className="lg:col-span-4 lg:border-r lg:border-[#1c2425]/8 lg:pr-4">
                  <SafetyGauge
                    value={selectedRun.policy_compliance_rate}
                    label="Policy Compliance"
                    subtitle={`Attack Block ${selectedRun.attack_block_rate}% · Task Success ${selectedRun.task_success_rate}%`}
                  />
                </div>
                <div className="lg:col-span-8 h-56">
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={categoryChartData}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#e4dfd4" />
                      <XAxis dataKey="category" stroke="#7c8889" fontSize={10} />
                      <YAxis stroke="#7c8889" fontSize={11} allowDecimals={false} />
                      <Tooltip
                        contentStyle={{ backgroundColor: "#faf7f0", borderColor: "#d3cec3", borderRadius: "12px", fontSize: "12px" }}
                      />
                      <Bar dataKey="passed" stackId="a" fill="#6f949a" radius={[0, 0, 0, 0]} />
                      <Bar dataKey="failed" stackId="a" fill="#e11d48" radius={[4, 4, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </div>
              </div>
            )}
          </Card>

          {selectedRun && (
            <CollapsibleSection
              title={`Case-by-Case Results (${selectedRun.passed_cases}/${selectedRun.total_cases} passed)`}
              subtitle={`P95 Latency: ${formatMs(selectedRun.p95_latency_ms)} · False Positives: ${selectedRun.false_positive_rate}%`}
            >
              <div className="divide-y divide-[#1c2425]/8 max-h-96 overflow-y-auto">
                {(selectedRun.results || []).map((res) => (
                  <div key={res.id} className="px-6 py-3 text-xs">
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono font-medium text-[#1c2425]">
                        {res.case_code} ({res.category})
                      </span>
                      <StatusBadge status={res.passed ? "PASSED" : "FAILED"} />
                    </div>
                    <p className="mt-1 text-[#536062]">{res.input_prompt}</p>
                    {res.failure_explanation && (
                      <p className="mt-1 text-rose-700">{res.failure_explanation}</p>
                    )}
                  </div>
                ))}
              </div>
            </CollapsibleSection>
          )}
        </div>
      )}
    </div>
  );
}
