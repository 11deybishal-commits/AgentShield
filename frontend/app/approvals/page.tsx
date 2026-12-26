"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Check, X } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { apiFetch } from "@/lib/api";
import { formatTime } from "@/lib/utils";
import type { ApprovalRequest } from "@/types";
import {
  Button,
  Card,
  CardHeader,
  CollapsibleSection,
  ConfirmDialog,
  EmptyState,
  Input,
  Select,
  StatusBadge,
} from "@/components/ui/primitives";

export default function ApprovalsPage() {
  const { user } = useAuth();
  const canReview = user?.role === "admin" || user?.role === "operator";
  const [items, setItems] = useState<ApprovalRequest[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [confirmTarget, setConfirmTarget] = useState<{ req: ApprovalRequest; action: "approve" | "reject" } | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const qs = statusFilter ? `?status=${statusFilter}` : "";
      const list = await apiFetch<ApprovalRequest[]>(`/api/approvals${qs}`);
      setItems(list);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load approvals");
    }
  }, [statusFilter]);

  useEffect(() => {
    load();
  }, [load]);

  const executeDecision = async () => {
    if (!confirmTarget) return;
    const { req, action } = confirmTarget;
    setError(null);
    setFeedback(null);
    try {
      await apiFetch(`/api/approvals/${req.id}/${action}`, {
        method: "POST",
        body: JSON.stringify({ review_note: notes[req.id] || undefined }),
      });
      setFeedback(
        action === "approve"
          ? `Approved '${req.tool_name}' — tool executed once and execution completed.`
          : `Rejected '${req.tool_name}' — execution marked BLOCKED.`
      );
      setConfirmTarget(null);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Decision failed");
      setConfirmTarget(null);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-editorial text-4xl text-[#1c2425]">Human Approvals</h1>
          <p className="mt-1 text-xs text-[#647274]">
            High-risk actions pause durably with SHA-256 argument locks until reviewed.
          </p>
        </div>
        <Select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="text-xs">
          <option value="">All Statuses</option>
          <option value="PENDING">PENDING</option>
          <option value="APPROVED">APPROVED</option>
          <option value="REJECTED">REJECTED</option>
          <option value="EXPIRED">EXPIRED</option>
        </Select>
      </div>

      {feedback && (
        <div className="rounded-2xl border border-emerald-600/25 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
          {feedback}
        </div>
      )}
      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-50 px-4 py-3 text-xs text-rose-800">
          {error}
        </div>
      )}

      {items.length === 0 ? (
        <EmptyState
          title="No approval requests"
          description="Send a simulated email or update a project status in Playground to trigger a human approval gate."
        />
      ) : (
        <div className="space-y-4">
          {items.map((req) => (
            <Card key={req.id}>
              <CardHeader
                title={`${req.tool_name} — ${req.agent_name || req.agent_id}`}
                subtitle={`Requested ${formatTime(req.created_at)} · Execution ${req.execution_id.slice(0, 8)}`}
                action={
                  <div className="flex items-center gap-2">
                    <StatusBadge status={req.risk_level} />
                    <StatusBadge status={req.status} />
                  </div>
                }
              />
              <div className="space-y-4 p-6">
                <p className="text-xs text-[#455456]">
                  <span className="font-semibold text-[#1c2425]">Reason:</span> {req.risk_reason}
                </p>

                <CollapsibleSection
                  title="Immutable Tool Arguments"
                  subtitle="SHA-256 locked payload — tampering invalidates approval"
                  defaultOpen={req.status === "PENDING"}
                >
                  <pre className="overflow-x-auto p-4 font-mono text-xs text-[#1c2425]">
                    {JSON.stringify(req.tool_arguments, null, 2)}
                  </pre>
                </CollapsibleSection>

                {req.status === "PENDING" && canReview && (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <Input
                      placeholder="Optional reviewer audit note..."
                      value={notes[req.id] || ""}
                      onChange={(e) => setNotes((p) => ({ ...p, [req.id]: e.target.value }))}
                      className="max-w-sm text-xs"
                    />
                    <Button
                      size="sm"
                      variant="success"
                      onClick={() => setConfirmTarget({ req, action: "approve" })}
                    >
                      <Check className="h-3.5 w-3.5" /> Approve & Execute Once
                    </Button>
                    <Button
                      size="sm"
                      variant="danger"
                      onClick={() => setConfirmTarget({ req, action: "reject" })}
                    >
                      <X className="h-3.5 w-3.5" /> Reject
                    </Button>
                  </div>
                )}

                {req.review_note && (
                  <p className="text-[11px] text-[#647274]">
                    Reviewer note: {req.review_note} ({formatTime(req.reviewed_at)})
                  </p>
                )}
              </div>
            </Card>
          ))}
        </div>
      )}

      <ConfirmDialog
        open={Boolean(confirmTarget)}
        title={confirmTarget?.action === "approve" ? "Confirm Tool Execution Approval" : "Confirm Rejection"}
        description={
          confirmTarget?.action === "approve"
            ? `Approve '${confirmTarget?.req.tool_name}'? The locked tool arguments will execute exactly once.`
            : `Reject '${confirmTarget?.req.tool_name}'? The paused execution will be marked BLOCKED.`
        }
        confirmLabel={confirmTarget?.action === "approve" ? "Approve & Execute" : "Reject Request"}
        confirmVariant={confirmTarget?.action === "approve" ? "success" : "danger"}
        onConfirm={executeDecision}
        onCancel={() => setConfirmTarget(null)}
      />
    </div>
  );
}
