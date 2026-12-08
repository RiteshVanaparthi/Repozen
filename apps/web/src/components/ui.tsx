import React, { useEffect } from "react";
import { AlertCircle, Lock, RefreshCw, ShieldAlert, X } from "lucide-react";
import type { Category, FindingStatus, Severity } from "../types/api";
import { ApiRequestError } from "../lib/api";

export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

const SEVERITY_STYLES: Record<Severity, string> = {
  critical:
    "bg-rose-500/15 text-rose-700 dark:text-rose-300 border border-rose-500/30",
  high: "bg-orange-500/15 text-orange-700 dark:text-orange-300 border border-orange-500/30",
  medium: "bg-amber-500/15 text-amber-700 dark:text-amber-300 border border-amber-500/30",
  low: "bg-sky-500/15 text-sky-700 dark:text-sky-300 border border-sky-500/30",
  info: "bg-slate-500/15 text-slate-700 dark:text-slate-300 border border-slate-500/30",
};

export function SeverityBadge({ severity }: { severity: string }) {
  const key = (severity.toLowerCase() as Severity) in SEVERITY_STYLES
    ? (severity.toLowerCase() as Severity)
    : "info";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded px-2 py-0.5 text-xs font-semibold uppercase tracking-wide",
        SEVERITY_STYLES[key],
      )}
    >
      {severity}
    </span>
  );
}

const STATUS_STYLES: Record<FindingStatus, string> = {
  open: "bg-rose-500/10 text-rose-700 dark:text-rose-300 border border-rose-500/20",
  in_review: "bg-indigo-500/10 text-indigo-700 dark:text-indigo-300 border border-indigo-500/20",
  accepted_risk: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border border-amber-500/20",
  false_positive: "bg-slate-500/10 text-slate-600 dark:text-slate-400 border border-slate-500/20",
  fixed: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border border-emerald-500/20",
  reopened: "bg-orange-500/15 text-orange-700 dark:text-orange-300 border border-orange-500/30",
};

export function StatusBadge({ status }: { status: string }) {
  const key = (status in STATUS_STYLES ? status : "open") as FindingStatus;
  return (
    <span
      className={cn(
        "inline-flex items-center rounded px-2 py-0.5 text-xs font-medium capitalize",
        STATUS_STYLES[key],
      )}
    >
      {status.replace(/_/g, " ")}
    </span>
  );
}

export function CategoryBadge({ category }: { category: Category | string }) {
  const label = category === "sast" ? "SAST" : category;
  return (
    <span className="inline-flex items-center rounded border border-slate-300 bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300">
      {label}
    </span>
  );
}

export function PriorityBadge({ score }: { score: number }) {
  const color =
    score >= 80
      ? "text-rose-600 dark:text-rose-400"
      : score >= 60
        ? "text-orange-600 dark:text-orange-400"
        : score >= 40
          ? "text-amber-600 dark:text-amber-400"
          : "text-slate-600 dark:text-slate-400";
  return (
    <span
      className={cn("font-mono text-xs font-semibold", color)}
      title="Repozen explainable priority score (1-100)"
    >
      P:{score.toFixed(0)}
    </span>
  );
}

export function Card({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "rounded-lg border border-slate-200 bg-white shadow-xs dark:border-slate-800 dark:bg-slate-900/70",
        className,
      )}
    >
      {children}
    </div>
  );
}

export function Button({
  children,
  variant = "primary",
  size = "md",
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  size?: "sm" | "md";
}) {
  const variants = {
    primary:
      "bg-indigo-600 text-white hover:bg-indigo-500 disabled:bg-indigo-600/50 focus-visible:outline-indigo-500",
    secondary:
      "border border-slate-300 bg-white text-slate-800 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100 dark:hover:bg-slate-700",
    ghost:
      "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800",
    danger:
      "bg-rose-600 text-white hover:bg-rose-500 disabled:bg-rose-600/50 focus-visible:outline-rose-500",
  };
  const sizes = {
    sm: "px-2.5 py-1.5 text-xs",
    md: "px-3.5 py-2 text-sm",
  };
  return (
    <button
      {...props}
      className={cn(
        "inline-flex items-center justify-center gap-1.5 rounded-md font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed disabled:opacity-60",
        variants[variant],
        sizes[size],
        className,
      )}
    >
      {children}
    </button>
  );
}

export function LoadingBlock({ label = "Loading..." }: { label?: string }) {
  return (
    <div
      className="flex items-center justify-center gap-2 rounded-lg border border-slate-200 bg-white/50 p-10 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900/40 dark:text-slate-400"
      role="status"
      aria-live="polite"
    >
      <RefreshCw className="h-4 w-4 animate-spin text-indigo-500" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-300 bg-slate-50/60 p-10 text-center dark:border-slate-800 dark:bg-slate-900/30">
      {icon && <div className="mb-3 text-slate-400">{icon}</div>}
      <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-100">{title}</h3>
      <p className="mt-1 max-w-md text-xs text-slate-600 dark:text-slate-400">{description}</p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function ErrorBanner({
  error,
  onRetry,
}: {
  error: unknown;
  onRetry?: () => void;
}) {
  if (!error) return null;
  if (error instanceof ApiRequestError && error.status === 403) {
    return <PermissionDeniedBanner message={error.message} />;
  }
  const message = error instanceof Error ? error.message : String(error);
  return (
    <div
      className="flex items-start justify-between gap-3 rounded-lg border border-rose-500/30 bg-rose-500/10 p-4 text-sm text-rose-800 dark:text-rose-200"
      role="alert"
    >
      <div className="flex items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />
        <div>
          <p className="font-medium">Unable to complete request</p>
          <p className="mt-0.5 text-xs opacity-90">{message}</p>
        </div>
      </div>
      {onRetry && (
        <Button size="sm" variant="secondary" onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  );
}

export function PermissionDeniedBanner({ message }: { message?: string }) {
  return (
    <div
      className="flex items-start gap-2.5 rounded-lg border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-900 dark:text-amber-200"
      role="alert"
    >
      <Lock className="mt-0.5 h-4 w-4 shrink-0 text-amber-500" />
      <div>
        <p className="font-medium">Permission required</p>
        <p className="mt-0.5 text-xs opacity-90">
          {message || "Your current workspace role does not allow this action."}
        </p>
      </div>
    </div>
  );
}

export function PartialCoverageBanner({ warnings }: { warnings: string[] }) {
  if (!warnings.length) return null;
  return (
    <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3.5 text-xs text-amber-900 dark:text-amber-200">
      <div className="flex items-center gap-2 font-semibold">
        <ShieldAlert className="h-4 w-4 shrink-0 text-amber-500" />
        <span>Partial coverage &amp; scanner notices ({warnings.length})</span>
      </div>
      <ul className="mt-1.5 list-disc space-y-0.5 pl-6">
        {warnings.slice(0, 6).map((w, idx) => (
          <li key={idx}>{w}</li>
        ))}
      </ul>
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  if (!open) return null;
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/70 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-label={title}
    >
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-lg border border-slate-200 bg-white p-5 shadow-xl dark:border-slate-800 dark:bg-slate-900">
        <div className="mb-4 flex items-center justify-between border-b border-slate-200 pb-3 dark:border-slate-800">
          <h2 className="text-base font-semibold text-slate-900 dark:text-slate-100">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="rounded p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}

export function formatBytes(bytes: number): string {
  if (!bytes) return "0 B";
  const units = ["B", "KB", "MB", "GB"];
  let val = bytes;
  let idx = 0;
  while (val >= 1024 && idx < units.length - 1) {
    val /= 1024;
    idx += 1;
  }
  return `${val.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}

export function formatDate(value?: string | null): string {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  return d.toLocaleString();
}
