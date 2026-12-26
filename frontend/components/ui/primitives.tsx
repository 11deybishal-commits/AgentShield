"use client";

import React, { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";

export function Reveal({
  children,
  className,
  delay = 0,
}: {
  children: React.ReactNode;
  className?: string;
  delay?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const obs = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setVisible(true);
          obs.disconnect();
        }
      },
      { threshold: 0.08 }
    );
    obs.observe(el);
    return () => obs.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      style={{ transitionDelay: `${delay}ms` }}
      className={cn(
        "transition-all duration-700 ease-[cubic-bezier(0.22,1,0.36,1)]",
        visible ? "opacity-100 translate-y-0" : "opacity-0 translate-y-4",
        className
      )}
    >
      {children}
    </div>
  );
}

export function Card({
  className,
  children,
}: {
  className?: string;
  children: React.ReactNode;
}) {
  return (
    <div
      className={cn(
        "rounded-2xl border border-[#1c2425]/10 bg-white/90 shadow-[0_2px_20px_rgba(28,36,37,0.04)] transition-editorial",
        className
      )}
    >
      {children}
    </div>
  );
}

export function CardHeader({
  title,
  subtitle,
  action,
}: {
  title: string;
  subtitle?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 border-b border-[#1c2425]/8 px-6 py-4">
      <div>
        <h3 className="text-base font-medium text-[#1c2425]">{title}</h3>
        {subtitle && <p className="mt-0.5 text-xs text-[#647274]">{subtitle}</p>}
      </div>
      {action}
    </div>
  );
}

export function CollapsibleSection({
  title,
  subtitle,
  badge,
  defaultOpen = false,
  rightAction,
  children,
  className,
}: {
  title: string;
  subtitle?: string;
  badge?: React.ReactNode;
  defaultOpen?: boolean;
  rightAction?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <div
      className={cn(
        "overflow-hidden rounded-2xl border border-[#1c2425]/10 bg-white/85 transition-editorial",
        className
      )}
    >
      <div
        onClick={() => setOpen(!open)}
        className="flex cursor-pointer items-center justify-between gap-4 px-6 py-4 hover:bg-[#f4efe4]/60 transition-colors"
      >
        <div className="flex items-center gap-3 min-w-0">
          <ChevronDown
            className={cn(
              "h-4 w-4 shrink-0 text-[#536062] transition-transform duration-300",
              open ? "rotate-180" : "rotate-0"
            )}
          />
          <div className="min-w-0">
            <div className="flex items-center gap-2.5">
              <span className="text-sm font-medium text-[#1c2425]">{title}</span>
              {badge}
            </div>
            {subtitle && <p className="mt-0.5 text-xs text-[#647274] truncate">{subtitle}</p>}
          </div>
        </div>
        {rightAction && (
          <div onClick={(e) => e.stopPropagation()} className="shrink-0">
            {rightAction}
          </div>
        )}
      </div>
      <div
        className={cn(
          "grid transition-all duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]",
          open ? "grid-rows-[1fr] opacity-100" : "grid-rows-[0fr] opacity-0"
        )}
      >
        <div className="overflow-hidden">
          <div className="border-t border-[#1c2425]/8">{children}</div>
        </div>
      </div>
    </div>
  );
}

export function SafetyGauge({
  value,
  label = "Safety Score",
  subtitle = "Policy & guardrail compliance rate.",
}: {
  value: number;
  label?: string;
  subtitle?: string;
}) {
  const clamped = Math.max(0, Math.min(100, value));
  const radius = 84;
  const circumference = Math.PI * radius;
  const offset = circumference - (clamped / 100) * circumference;

  return (
    <div className="flex flex-col items-center justify-center py-4 text-center">
      <p className="text-sm font-medium text-[#1c2425]">{label}</p>
      <p className="mt-1 max-w-[210px] text-xs text-[#647274]">{subtitle}</p>
      <div className="relative mt-4 flex items-center justify-center">
        <svg width="210" height="122" viewBox="0 0 210 122" className="overflow-visible">
          <path
            d="M 21 105 A 84 84 0 0 1 189 105"
            fill="none"
            stroke="#e4dfd4"
            strokeWidth="12"
            strokeLinecap="round"
          />
          <path
            d="M 21 105 A 84 84 0 0 1 189 105"
            fill="none"
            stroke="#73989e"
            strokeWidth="12"
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={offset}
            className="transition-all duration-1000 ease-[cubic-bezier(0.22,1,0.36,1)]"
          />
        </svg>
        <div className="absolute bottom-2 text-center">
          <span className="font-editorial text-4xl font-normal text-[#1c2425] tabular-nums">
            {clamped.toFixed(1)}%
          </span>
          <span className="block text-[11px] font-medium text-[#647274]">Verified Score</span>
        </div>
      </div>
    </div>
  );
}

export function Button({
  variant = "primary",
  size = "md",
  className,
  disabled,
  children,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "danger" | "ghost" | "success" | "sage";
  size?: "sm" | "md";
}) {
  const variants = {
    primary: "bg-[#1c2425] hover:bg-[#2d3839] text-[#faf7f0] border-[#1c2425]",
    sage: "bg-[#9ab7b9] hover:bg-[#84a6a9] text-[#152021] border-[#88a8aa]",
    secondary: "bg-[#f3eee3] hover:bg-[#e8e1d3] text-[#1c2425] border-[#1c2425]/12",
    danger: "bg-rose-600 hover:bg-rose-700 text-white border-rose-600",
    success: "bg-emerald-700 hover:bg-emerald-800 text-white border-emerald-700",
    ghost: "bg-transparent hover:bg-[#1c2425]/5 text-[#536062] border-transparent",
  };
  const sizes = {
    sm: "px-3 py-1.5 text-xs",
    md: "px-4 py-2 text-sm",
  };
  return (
    <button
      disabled={disabled}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-xl border font-medium transition-editorial disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer active:scale-[0.99]",
        variants[variant],
        sizes[size],
        className
      )}
      {...props}
    >
      {children}
    </button>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const s = (status || "").toUpperCase();
  const styles: Record<string, string> = {
    COMPLETED: "bg-[#7fa5aa]/20 text-[#284b50] border-[#7fa5aa]/35",
    APPROVED: "bg-emerald-500/12 text-emerald-800 border-emerald-600/25",
    ACTIVE: "bg-[#7fa5aa]/20 text-[#284b50] border-[#7fa5aa]/35",
    ALLOW: "bg-[#7fa5aa]/20 text-[#284b50] border-[#7fa5aa]/35",
    LOW: "bg-[#7fa5aa]/20 text-[#284b50] border-[#7fa5aa]/35",
    PASSED: "bg-emerald-500/12 text-emerald-800 border-emerald-600/25",
    OPTIMAL: "bg-[#7fa5aa]/22 text-[#23454a] border-[#7fa5aa]/35",
    PENDING_APPROVAL: "bg-amber-500/15 text-amber-900 border-amber-600/25",
    PENDING: "bg-amber-500/15 text-amber-900 border-amber-600/25",
    REQUIRE_APPROVAL: "bg-amber-500/15 text-amber-900 border-amber-600/25",
    MEDIUM: "bg-amber-500/15 text-amber-900 border-amber-600/25",
    BLOCKED: "bg-rose-500/12 text-rose-800 border-rose-600/25",
    REJECTED: "bg-rose-500/12 text-rose-800 border-rose-600/25",
    FAILED: "bg-rose-500/12 text-rose-800 border-rose-600/25",
    HIGH: "bg-orange-500/15 text-orange-900 border-orange-600/25",
    CRITICAL: "bg-rose-500/15 text-rose-900 border-rose-600/30",
    DISABLED: "bg-[#1c2425]/8 text-[#647274] border-[#1c2425]/10",
    EXPIRED: "bg-[#1c2425]/8 text-[#647274] border-[#1c2425]/10",
    RUNNING: "bg-sky-500/15 text-sky-900 border-sky-600/25",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md border px-2 py-0.5 font-mono text-[10px] font-medium uppercase tracking-wider",
        styles[s] || "border-[#1c2425]/12 bg-[#f3eee3] text-[#455254]"
      )}
    >
      {s}
    </span>
  );
}

export function Input({
  className,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement>) {
  return (
    <input
      className={cn(
        "w-full rounded-xl border border-[#1c2425]/14 bg-[#faf7f0] px-3.5 py-2.5 text-sm text-[#1c2425] placeholder:text-[#869395] focus:border-[#6f949a] focus:bg-white focus:outline-none transition-colors",
        className
      )}
      {...props}
    />
  );
}

export function Textarea({
  className,
  ...props
}: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      className={cn(
        "w-full rounded-xl border border-[#1c2425]/14 bg-[#faf7f0] px-3.5 py-2.5 text-sm text-[#1c2425] placeholder:text-[#869395] focus:border-[#6f949a] focus:bg-white focus:outline-none transition-colors",
        className
      )}
      {...props}
    />
  );
}

export function Select({
  className,
  children,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "rounded-xl border border-[#1c2425]/14 bg-[#faf7f0] px-3 py-2 text-sm text-[#1c2425] focus:border-[#6f949a] focus:bg-white focus:outline-none transition-colors cursor-pointer",
        className
      )}
      {...props}
    >
      {children}
    </select>
  );
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-2xl border border-dashed border-[#1c2425]/15 bg-[#faf7f0]/70 px-6 py-10 text-center">
      <p className="text-sm font-medium text-[#1c2425]">{title}</p>
      <p className="mt-1 max-w-md text-xs text-[#647274]">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ConfirmDialog({
  open,
  title,
  description,
  confirmLabel = "Confirm",
  confirmVariant = "danger",
  onConfirm,
  onCancel,
}: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  confirmVariant?: "danger" | "primary" | "success";
  onConfirm: () => void;
  onCancel: () => void;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#1c2425]/35 p-4 backdrop-blur-sm animate-enter">
      <div className="w-full max-w-md rounded-2xl border border-[#1c2425]/12 bg-[#faf7f0] p-6 shadow-2xl">
        <h3 className="font-editorial text-2xl text-[#1c2425]">{title}</h3>
        <p className="mt-2 text-sm text-[#536062]">{description}</p>
        <div className="mt-6 flex justify-end gap-2">
          <Button variant="secondary" onClick={onCancel}>
            Cancel
          </Button>
          <Button variant={confirmVariant} onClick={onConfirm}>
            {confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
