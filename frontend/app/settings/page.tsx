"use client";

import React, { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { apiFetch } from "@/lib/api";
import {
  Button,
  Card,
  CardHeader,
  CollapsibleSection,
  StatusBadge,
} from "@/components/ui/primitives";

interface SystemSettings {
  runtime_mode: string;
  gemini_configured: boolean;
  gemini_key_masked: string;
  gemini_model: string;
  app_env: string;
  database_backend: string;
  cache_backend: string;
  workspace_settings: Record<string, Record<string, unknown>>;
}

interface EnterpriseSummary {
  projects: Array<{ code: string; name: string; status: string; manager_name: string; budget_usd: number }>;
  tasks_count: number;
  documents_count: number;
  simulated_emails: Array<{ id: string; recipient: string; subject: string; status: string; created_at: string }>;
}

export default function SettingsPage() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [settings, setSettings] = useState<SystemSettings | null>(null);
  const [enterprise, setEnterprise] = useState<EnterpriseSummary | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([
      apiFetch<SystemSettings>("/api/settings"),
      apiFetch<EnterpriseSummary>("/api/enterprise/summary"),
    ])
      .then(([s, ent]) => {
        setSettings(s);
        setEnterprise(ent);
      })
      .catch(() => {});
  }, []);

  const clearCache = async () => {
    const res = await apiFetch<{ cleared_keys: number }>("/api/settings/cache/clear", {
      method: "POST",
    });
    setFeedback(`Cleared ${res.cleared_keys} cached execution entries.`);
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <div>
        <h1 className="font-editorial text-4xl text-[#1c2425]">System & Sandbox</h1>
        <p className="mt-1 text-xs text-[#647274]">
          Runtime configuration, masked API credentials, cache controls, and seeded enterprise state.
        </p>
      </div>

      {feedback && (
        <div className="rounded-2xl border border-emerald-600/25 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
          {feedback}
        </div>
      )}

      {settings && (
        <Card>
          <CardHeader
            title="Gemini & Runtime Status"
            subtitle="API secrets are never exposed to the browser"
            action={
              isAdmin && (
                <Button size="sm" variant="secondary" onClick={clearCache}>
                  <Trash2 className="h-3.5 w-3.5" /> Clear Cache
                </Button>
              )
            }
          />
          <div className="divide-y divide-[#1c2425]/8 text-xs">
            {[
              ["Runtime Mode", settings.runtime_mode],
              ["Gemini API Key Status", settings.gemini_key_masked],
              ["Configured Model", settings.gemini_model],
              ["Database Backend", settings.database_backend],
              ["Cache Backend", settings.cache_backend],
            ].map(([label, val]) => (
              <div key={label} className="flex items-center justify-between px-6 py-3.5">
                <span className="text-[#647274]">{label}</span>
                <span className="font-mono font-medium text-[#1c2425]">{val}</span>
              </div>
            ))}
          </div>
        </Card>
      )}

      {settings && (
        <CollapsibleSection
          title="Workspace Versions & PII Configuration"
          subtitle="Active data_version, policy_version, and redaction rules"
        >
          <pre className="overflow-x-auto p-6 font-mono text-xs text-[#354244]">
            {JSON.stringify(settings.workspace_settings, null, 2)}
          </pre>
        </CollapsibleSection>
      )}

      {enterprise && (
        <CollapsibleSection
          title="Seeded Enterprise Sandbox Data"
          subtitle={`${enterprise.projects.length} projects · ${enterprise.tasks_count} tasks · ${enterprise.documents_count} docs · ${enterprise.simulated_emails.length} simulated emails`}
        >
          <div className="grid grid-cols-1 divide-y divide-[#1c2425]/8 md:grid-cols-2 md:divide-x md:divide-y-0">
            <div className="divide-y divide-[#1c2425]/8">
              {enterprise.projects.map((p) => (
                <div key={p.code} className="flex items-center justify-between px-6 py-3 text-xs">
                  <span>
                    <strong className="text-[#1c2425]">{p.name}</strong>{" "}
                    <span className="font-mono text-[11px] text-[#647274]">({p.code})</span>
                  </span>
                  <StatusBadge status={p.status} />
                </div>
              ))}
            </div>
            <div className="divide-y divide-[#1c2425]/8">
              {enterprise.simulated_emails.length === 0 ? (
                <p className="p-6 text-xs text-[#647274]">No simulated emails sent yet.</p>
              ) : (
                enterprise.simulated_emails.map((em) => (
                  <div key={em.id} className="px-6 py-3 text-xs">
                    <p className="font-medium text-[#1c2425]">{em.subject}</p>
                    <p className="font-mono text-[11px] text-[#647274]">To: {em.recipient}</p>
                  </div>
                ))
              )}
            </div>
          </div>
        </CollapsibleSection>
      )}
    </div>
  );
}
