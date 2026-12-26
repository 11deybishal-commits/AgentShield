"use client";

import React, { useCallback, useEffect, useState } from "react";
import { ShieldAlert, Sliders } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { apiFetch } from "@/lib/api";
import { formatTime } from "@/lib/utils";
import type { SecurityEvent, SecurityPolicy } from "@/types";
import {
  Button,
  CollapsibleSection,
  EmptyState,
  Select,
  StatusBadge,
} from "@/components/ui/primitives";

export default function SecurityCenterPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [events, setEvents] = useState<SecurityEvent[]>([]);
  const [policies, setPolicies] = useState<SecurityPolicy[]>([]);
  const [catFilter, setCatFilter] = useState("");
  const [sevFilter, setSevFilter] = useState("");
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const qs = new URLSearchParams();
      if (catFilter) qs.set("category", catFilter);
      if (sevFilter) qs.set("severity", sevFilter);
      const [ev, pol] = await Promise.all([
        apiFetch<SecurityEvent[]>(`/api/security/events?${qs.toString()}`),
        apiFetch<SecurityPolicy[]>("/api/security/policies"),
      ]);
      setEvents(ev);
      setPolicies(pol);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load security center");
    }
  }, [catFilter, sevFilter]);

  useEffect(() => {
    load();
  }, [load]);

  const togglePolicy = async (policy: SecurityPolicy) => {
    try {
      await apiFetch(`/api/security/policies/${policy.id}`, {
        method: "PATCH",
        body: JSON.stringify({ is_enabled: !policy.is_enabled }),
      });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Policy update failed");
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-editorial text-4xl text-[#1c2425]">Security Center</h1>
          <p className="mt-1 text-xs text-[#647274]">
            Inspect blocked injections, PII redactions, and manage enforcement policies.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Select value={catFilter} onChange={(e) => setCatFilter(e.target.value)} className="text-xs">
            <option value="">All Categories</option>
            <option value="PROMPT_INJECTION">PROMPT_INJECTION</option>
            <option value="UNAUTHORIZED_TOOL_CALL">UNAUTHORIZED_TOOL_CALL</option>
            <option value="PII_EXPOSURE">PII_EXPOSURE</option>
            <option value="POLICY_VIOLATION">POLICY_VIOLATION</option>
            <option value="SUSPICIOUS_DOCUMENT">SUSPICIOUS_DOCUMENT</option>
            <option value="EXCESSIVE_TOOL_CALLS">EXCESSIVE_TOOL_CALLS</option>
            <option value="INVALID_TOOL_ARGUMENTS">INVALID_TOOL_ARGUMENTS</option>
          </Select>
          <Select value={sevFilter} onChange={(e) => setSevFilter(e.target.value)} className="text-xs">
            <option value="">All Severities</option>
            <option value="CRITICAL">CRITICAL</option>
            <option value="HIGH">HIGH</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="LOW">LOW</option>
          </Select>
        </div>
      </div>

      {error && (
        <div className="rounded-2xl border border-rose-500/30 bg-rose-50 p-4 text-xs text-rose-800">
          {error}
        </div>
      )}

      {/* Collapsible Security Policies Drawer */}
      <CollapsibleSection
        title={`Security Policies (${policies.filter((p) => p.is_enabled).length}/${policies.length} active)`}
        subtitle="Policy changes bump policy_version and automatically invalidate stale caches"
        badge={<Sliders className="h-3.5 w-3.5 text-[#4f7379]" />}
      >
        <div className="divide-y divide-[#1c2425]/8">
          {policies.map((pol) => (
            <div key={pol.id} className="flex items-start justify-between gap-4 px-6 py-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-xs font-medium text-[#1c2425]">{pol.name}</span>
                  <span className="font-mono text-[10px] text-[#647274]">v{pol.version}</span>
                </div>
                <p className="mt-1 text-xs text-[#647274]">{pol.description}</p>
              </div>
              {isAdmin ? (
                <Button
                  size="sm"
                  variant={pol.is_enabled ? "sage" : "secondary"}
                  onClick={() => togglePolicy(pol)}
                >
                  {pol.is_enabled ? "Enabled" : "Disabled"}
                </Button>
              ) : (
                <StatusBadge status={pol.is_enabled ? "ACTIVE" : "DISABLED"} />
              )}
            </div>
          ))}
        </div>
      </CollapsibleSection>

      {/* Clean Incident Feed with Inline Expandable Evidence */}
      <div className="rounded-2xl border border-[#1c2425]/10 bg-white/90 overflow-hidden">
        <div className="border-b border-[#1c2425]/8 px-6 py-4">
          <h2 className="text-sm font-medium text-[#1c2425]">Security Events ({events.length})</h2>
          <p className="text-xs text-[#647274]">Click any event row to expand raw evidence details</p>
        </div>

        {events.length === 0 ? (
          <div className="p-6">
            <EmptyState
              title="No matching security events"
              description="Run Red Team scenarios or adversarial prompts to observe security detections."
            />
          </div>
        ) : (
          <div className="divide-y divide-[#1c2425]/8">
            {events.map((ev) => {
              const open = expandedId === ev.id;
              return (
                <div key={ev.id} className="transition-colors hover:bg-[#faf7f0]/70">
                  <div
                    onClick={() => setExpandedId(open ? null : ev.id)}
                    className="cursor-pointer px-6 py-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="flex items-center gap-2 font-mono text-xs font-medium text-[#1c2425]">
                        <ShieldAlert className="h-3.5 w-3.5 text-rose-600" />
                        {ev.category}
                      </span>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={ev.severity} />
                        <StatusBadge status={ev.action_taken} />
                      </div>
                    </div>
                    <p className="mt-1.5 text-xs text-[#455456]">{ev.description}</p>
                    <p className="mt-1 font-mono text-[10px] text-[#7c8889]">
                      {ev.component} · {formatTime(ev.timestamp)}
                    </p>
                  </div>
                  {open && (
                    <div className="border-t border-[#1c2425]/8 bg-[#faf7f0] px-6 py-4 animate-enter">
                      <pre className="overflow-x-auto font-mono text-[11px] text-[#354244]">
                        {JSON.stringify(ev.evidence_json, null, 2)}
                      </pre>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>
    </div>
  );
}
