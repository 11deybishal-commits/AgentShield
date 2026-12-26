"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { Lock, ShieldCheck } from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { Button, Card, Input, Select } from "@/components/ui/primitives";

const DEMO_ACCOUNTS = [
  {
    label: "Admin — Full configuration, policies, approvals & evaluations",
    email: "admin@agentshield.local",
    password: "AdminPassword123!",
  },
  {
    label: "Operator — Execute agents, inspect traces & approve actions",
    email: "operator@agentshield.local",
    password: "OperatorPassword123!",
  },
  {
    label: "Viewer — Read-only dashboards & audit reports",
    email: "viewer@agentshield.local",
    password: "ViewerPassword123!",
  },
];

export default function LoginPage() {
  const { login } = useAuth();
  const router = useRouter();
  const [selectedRoleIdx, setSelectedRoleIdx] = useState(0);
  const [email, setEmail] = useState(DEMO_ACCOUNTS[0].email);
  const [password, setPassword] = useState(DEMO_ACCOUNTS[0].password);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleRoleChange = (idx: number) => {
    setSelectedRoleIdx(idx);
    setEmail(DEMO_ACCOUNTS[idx].email);
    setPassword(DEMO_ACCOUNTS[idx].password);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="sage-hero-gradient flex min-h-screen items-center justify-center px-4 py-12">
      <div className="w-full max-w-md space-y-6 animate-enter">
        <div className="text-center">
          <div className="mx-auto flex h-11 w-11 items-center justify-center rounded-2xl border border-[#1c2425]/12 bg-white/80 text-[#1c2425] shadow-sm">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <h1 className="font-editorial mt-4 text-4xl font-normal text-[#1c2425]">
            AgentShield
          </h1>
          <p className="mt-1.5 text-sm text-[#536062]">
            Precision AI Agent Security & Governance Control Plane
          </p>
        </div>

        <Card className="p-7">
          <form onSubmit={handleSubmit} className="space-y-4">
            {error && (
              <div className="rounded-xl border border-rose-500/30 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-800">
                {error}
              </div>
            )}

            <div>
              <label className="mb-1.5 block text-xs font-medium text-[#536062]">
                Quick Demo Account
              </label>
              <Select
                value={selectedRoleIdx}
                onChange={(e) => handleRoleChange(Number(e.target.value))}
                className="w-full text-xs"
              >
                {DEMO_ACCOUNTS.map((acc, idx) => (
                  <option key={acc.email} value={idx}>
                    {acc.label}
                  </option>
                ))}
              </Select>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-[#536062]">
                Email Address
              </label>
              <Input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-medium text-[#536062]">
                Password
              </label>
              <Input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>

            <Button type="submit" className="w-full py-2.5" disabled={submitting}>
              <Lock className="h-3.5 w-3.5" />
              {submitting ? "Signing in..." : "Enter Control Plane"}
            </Button>
          </form>
        </Card>
      </div>
    </div>
  );
}
