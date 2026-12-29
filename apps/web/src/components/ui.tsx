import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertCircle,
  AlertTriangle,
  ArrowUp,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Copy,
  HelpCircle,
  Info,
  KeyRound,
  Lock,
  Minus,
  OctagonAlert,
  Package,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  ShieldCheck,
  ShieldOff,
  Terminal,
  X,
} from "lucide-react";
import type { Category, FindingStatus, Severity } from "../types/api";
import { ApiRequestError } from "../lib/api";
import { cn } from "../lib/utils";

/* -------------------------------------------------------------------------- */
/* Badges: Severity (color-independent icon + label), Status, Category, etc.  */
/* -------------------------------------------------------------------------- */

const SEVERITY_CONFIG: Record<
  Severity,
  { style: string; icon: React.ReactNode; label: string }
> = {
  critical: {
    style:
      "bg-[var(--sev-critical-bg)] text-[var(--sev-critical-text)] border-[var(--sev-critical-border)]",
    icon: <OctagonAlert className="h-3 w-3 shrink-0" aria-hidden="true" />,
    label: "Critical",
  },
  high: {
    style:
      "bg-[var(--sev-high-bg)] text-[var(--sev-high-text)] border-[var(--sev-high-border)]",
    icon: <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />,
    label: "High",
  },
  medium: {
    style:
      "bg-[var(--sev-medium-bg)] text-[var(--sev-medium-text)] border-[var(--sev-medium-border)]",
    icon: <ArrowUp className="h-3 w-3 shrink-0" aria-hidden="true" />,
    label: "Medium",
  },
  low: {
    style:
      "bg-[var(--sev-low-bg)] text-[var(--sev-low-text)] border-[var(--sev-low-border)]",
    icon: <Minus className="h-3 w-3 shrink-0" aria-hidden="true" />,
    label: "Low",
  },
  info: {
    style:
      "bg-[var(--sev-info-bg)] text-[var(--sev-info-text)] border-[var(--sev-info-border)]",
    icon: <Info className="h-3 w-3 shrink-0" aria-hidden="true" />,
    label: "Info",
  },
};

export function SeverityBadge({ severity, compact = false }: { severity: string; compact?: boolean }) {
  const normalized = severity.toLowerCase();
  const key: Severity = normalized in SEVERITY_CONFIG ? (normalized as Severity) : "info";
  const cfg = SEVERITY_CONFIG[key];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md border font-semibold whitespace-nowrap",
        compact ? "px-1.5 py-0.5 text-[11px]" : "px-2 py-0.5 text-[11px]",
        cfg.style,
      )}
    >
      {cfg.icon}
      <span>{severity.toLowerCase() === key ? cfg.label : severity}</span>
    </span>
  );
}

const GENERIC_STATUS_MAP: Record<string, { style: string; dot: string; label?: string }> = {
  open: {
    style: "bg-[var(--sev-critical-bg)] text-[var(--sev-critical-text)] border-[var(--sev-critical-border)]",
    dot: "bg-[var(--sev-critical)]",
    label: "open",
  },
  in_review: {
    style: "bg-[var(--accent-subtle)] text-[var(--accent-text)] border-[var(--accent-border)]",
    dot: "bg-[var(--accent)]",
    label: "in review",
  },
  accepted_risk: {
    style: "bg-[var(--warning-subtle)] text-[var(--warning-text)] border-[var(--warning-border)]",
    dot: "bg-[var(--warning)]",
    label: "accepted risk",
  },
  false_positive: {
    style: "bg-[var(--sev-info-bg)] text-[var(--sev-info-text)] border-[var(--sev-info-border)]",
    dot: "bg-[var(--sev-info)]",
    label: "false positive",
  },
  fixed: {
    style: "bg-[var(--success-subtle)] text-[var(--success-text)] border-[var(--success-border)]",
    dot: "bg-[var(--success)]",
    label: "fixed",
  },
  reopened: {
    style: "bg-[var(--sev-high-bg)] text-[var(--sev-high-text)] border-[var(--sev-high-border)]",
    dot: "bg-[var(--sev-high)]",
    label: "reopened",
  },
  ready: {
    style: "bg-[var(--success-subtle)] text-[var(--success-text)] border-[var(--success-border)]",
    dot: "bg-[var(--success)]",
  },
  scanned: {
    style: "bg-[var(--success-subtle)] text-[var(--success-text)] border-[var(--success-border)]",
    dot: "bg-[var(--success)]",
  },
  succeeded: {
    style: "bg-[var(--success-subtle)] text-[var(--success-text)] border-[var(--success-border)]",
    dot: "bg-[var(--success)]",
  },
  pass: {
    style: "bg-[var(--success-subtle)] text-[var(--success-text)] border-[var(--success-border)]",
    dot: "bg-[var(--success)]",
  },
  verified: {
    style: "bg-[var(--success-subtle)] text-[var(--success-text)] border-[var(--success-border)]",
    dot: "bg-[var(--success)]",
  },
  not_detected: {
    style: "bg-[var(--success-subtle)] text-[var(--success-text)] border-[var(--success-border)]",
    dot: "bg-[var(--success)]",
    label: "not detected",
  },
  indexing: {
    style: "bg-[var(--cyan-subtle)] text-[var(--cyan-text)] border-[var(--cyan-border)]",
    dot: "bg-[var(--cyan)] animate-pulse",
  },
  running: {
    style: "bg-[var(--cyan-subtle)] text-[var(--cyan-text)] border-[var(--cyan-border)]",
    dot: "bg-[var(--cyan)] animate-pulse",
  },
  queued: {
    style: "bg-[var(--accent-subtle)] text-[var(--accent-text)] border-[var(--accent-border)]",
    dot: "bg-[var(--accent)]",
  },
  pending: {
    style: "bg-[var(--accent-subtle)] text-[var(--accent-text)] border-[var(--accent-border)]",
    dot: "bg-[var(--accent)]",
  },
  degraded: {
    style: "bg-[var(--warning-subtle)] text-[var(--warning-text)] border-[var(--warning-border)]",
    dot: "bg-[var(--warning)]",
  },
  inconclusive: {
    style: "bg-[var(--warning-subtle)] text-[var(--warning-text)] border-[var(--warning-border)]",
    dot: "bg-[var(--warning)]",
  },
  skipped: {
    style: "bg-[var(--sev-info-bg)] text-[var(--sev-info-text)] border-[var(--sev-info-border)]",
    dot: "bg-[var(--sev-info)]",
  },
  cancelled: {
    style: "bg-[var(--sev-info-bg)] text-[var(--sev-info-text)] border-[var(--sev-info-border)]",
    dot: "bg-[var(--sev-info)]",
  },
  failed: {
    style: "bg-[var(--danger-subtle)] text-[var(--danger-text)] border-[var(--danger-border)]",
    dot: "bg-[var(--danger)]",
  },
  fail: {
    style: "bg-[var(--danger-subtle)] text-[var(--danger-text)] border-[var(--danger-border)]",
    dot: "bg-[var(--danger)]",
  },
  error: {
    style: "bg-[var(--danger-subtle)] text-[var(--danger-text)] border-[var(--danger-border)]",
    dot: "bg-[var(--danger)]",
  },
  still_present: {
    style: "bg-[var(--danger-subtle)] text-[var(--danger-text)] border-[var(--danger-border)]",
    dot: "bg-[var(--danger)]",
  },
};

export function StatusBadge({ status }: { status: FindingStatus | string }) {
  const key = status.toLowerCase();
  const cfg = GENERIC_STATUS_MAP[key] || {
    style: "bg-[var(--bg-subtle)] text-[var(--text-secondary)] border-[var(--border-default)]",
    dot: "bg-[var(--text-muted)]",
  };
  const label = cfg.label || key.replace(/_/g, " ");
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap",
        cfg.style,
      )}
    >
      <span className={cn("h-1.5 w-1.5 shrink-0 rounded-full", cfg.dot)} aria-hidden="true" />
      <span>{label}</span>
    </span>
  );
}

const CATEGORY_CONFIG: Record<string, { label: string; icon: React.ReactNode; style: string }> = {
  dependency: {
    label: "Dependency",
    icon: <Package className="h-3 w-3 shrink-0" aria-hidden="true" />,
    style: "border-[var(--border-default)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]",
  },
  secret: {
    label: "Secret",
    icon: <KeyRound className="h-3 w-3 shrink-0" aria-hidden="true" />,
    style: "border-[var(--warning-border)] bg-[var(--warning-subtle)] text-[var(--warning-text)]",
  },
  sast: {
    label: "SAST",
    icon: <Terminal className="h-3 w-3 shrink-0" aria-hidden="true" />,
    style: "border-[var(--cyan-border)] bg-[var(--cyan-subtle)] text-[var(--cyan-text)]",
  },
};

export function CategoryBadge({ category }: { category: Category | string }) {
  const cfg = CATEGORY_CONFIG[category.toLowerCase()] || {
    label: category,
    icon: <ShieldAlert className="h-3 w-3 shrink-0" aria-hidden="true" />,
    style: "border-[var(--border-default)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap",
        cfg.style,
      )}
    >
      {cfg.icon}
      <span>{cfg.label}</span>
    </span>
  );
}

export function PriorityBadge({ score }: { score: number }) {
  const rounded = score.toFixed(0);
  const style =
    score >= 80
      ? "text-[var(--sev-critical-text)] bg-[var(--sev-critical-bg)] border-[var(--sev-critical-border)]"
      : score >= 60
        ? "text-[var(--sev-high-text)] bg-[var(--sev-high-bg)] border-[var(--sev-high-border)]"
        : score >= 40
          ? "text-[var(--sev-medium-text)] bg-[var(--sev-medium-bg)] border-[var(--sev-medium-border)]"
          : "text-[var(--text-muted)] bg-[var(--bg-subtle)] border-[var(--border-default)]";
  return (
    <span
      className={cn(
        "tabular-nums inline-flex items-center rounded-md border px-1.5 py-0.5 font-mono text-[11px] font-semibold whitespace-nowrap",
        style,
      )}
      title="Repozen explainable priority score (1-100)"
    >
      P:{rounded}
    </span>
  );
}

export function ReachabilityBadge({ status }: { status?: string | null }) {
  if (!status) {
    return (
      <span
        className="inline-flex items-center gap-1 rounded-md border border-[var(--border-default)] bg-[var(--bg-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-muted)]"
        title="Source-import reachability metadata is not populated for this item yet"
      >
        <HelpCircle className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>Not assessed</span>
      </span>
    );
  }
  if (status === "probable_reachable") {
    return (
      <span
        className="inline-flex items-center gap-1 rounded-md border border-[var(--warning-border)] bg-[var(--warning-subtle)] px-2 py-0.5 text-[11px] font-medium text-[var(--warning-text)]"
        title="Matching import found in an entry point; execution of the vulnerable code path is NOT proven"
      >
        <AlertTriangle className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>Probable (import)</span>
      </span>
    );
  }
  if (status === "appears_used") {
    return (
      <span
        className="inline-flex items-center gap-1 rounded-md border border-[var(--cyan-border)] bg-[var(--cyan-subtle)] px-2 py-0.5 text-[11px] font-medium text-[var(--cyan-text)]"
        title="Matching import exists in indexed source; reachability to vulnerable code path is unknown"
      >
        <Info className="h-3 w-3 shrink-0" aria-hidden="true" />
        <span>Appears used</span>
      </span>
    );
  }
  return (
    <span
      className="inline-flex items-center gap-1 rounded-md border border-[var(--border-default)] bg-[var(--bg-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)]"
      title="No matching import found; this does not prove the dependency is unreachable"
    >
      <HelpCircle className="h-3 w-3 shrink-0" aria-hidden="true" />
      <span>Unknown</span>
    </span>
  );
}

export function Badge({
  children,
  tone = "neutral",
  className,
}: {
  children: React.ReactNode;
  tone?: "neutral" | "accent" | "cyan" | "success" | "warning" | "danger";
  className?: string;
}) {
  const tones = {
    neutral: "border-[var(--border-default)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]",
    accent: "border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[var(--accent-text)]",
    cyan: "border-[var(--cyan-border)] bg-[var(--cyan-subtle)] text-[var(--cyan-text)]",
    success: "border-[var(--success-border)] bg-[var(--success-subtle)] text-[var(--success-text)]",
    warning: "border-[var(--warning-border)] bg-[var(--warning-subtle)] text-[var(--warning-text)]",
    danger: "border-[var(--danger-border)] bg-[var(--danger-subtle)] text-[var(--danger-text)]",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap",
        tones[tone],
        className,
      )}
    >
      {children}
    </span>
  );
}

/* -------------------------------------------------------------------------- */
/* Glass Surfaces, Cards & Metric Cards                                       */
/* -------------------------------------------------------------------------- */

export type SurfaceVariant =
  | "solid"
  | "primary"
  | "floating"
  | "subtle"
  | "elevated"
  | "modal"
  | "interactive";

const SURFACE_CLASSES: Record<SurfaceVariant, string> = {
  solid: "rz-surface-solid",
  primary: "rz-glass-primary",
  floating: "rz-glass-floating",
  subtle: "rz-glass-subtle",
  elevated: "rz-glass-elevated",
  modal: "rz-glass-modal",
  interactive: "rz-glass-interactive",
};

export function GlassPanel({
  children,
  variant = "primary",
  rim = false,
  className,
}: {
  children: React.ReactNode;
  variant?: SurfaceVariant;
  rim?: boolean;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "overflow-hidden rounded-[16px]",
        SURFACE_CLASSES[variant],
        className,
      )}
    >
      {rim && <div aria-hidden="true" className="rz-rim-line w-full" />}
      {children}
    </div>
  );
}

export function Card({
  children,
  className,
  interactive = false,
  variant = "solid",
}: {
  children: React.ReactNode;
  className?: string;
  interactive?: boolean;
  variant?: "solid" | "glass" | "subtle" | "elevated";
}) {
  const baseClass =
    variant === "glass"
      ? "rz-glass-primary"
      : variant === "subtle"
        ? "rz-glass-subtle"
        : variant === "elevated"
          ? "rz-glass-elevated"
          : "rz-surface-solid";

  return (
    <div
      className={cn(
        "rounded-[14px]",
        interactive ? "rz-glass-interactive" : baseClass,
        className,
      )}
    >
      {children}
    </div>
  );
}

export function CardHeader({
  title,
  description,
  icon,
  actions,
  className,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  icon?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] px-5 py-3.5",
        className,
      )}
    >
      <div className="min-w-0">
        <h2 className="flex items-center gap-2 text-[13.5px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
          {icon && <span className="text-[var(--text-muted)]">{icon}</span>}
          <span className="truncate">{title}</span>
        </h2>
        {description && (
          <div className="mt-0.5 text-[11.5px] text-[var(--text-muted)]">{description}</div>
        )}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function MetricCard({
  label,
  value,
  subtext,
  icon,
  tone = "neutral",
  to,
}: {
  label: string;
  value: React.ReactNode;
  subtext?: React.ReactNode;
  icon?: React.ReactNode;
  tone?: "neutral" | "accent" | "danger" | "success" | "warning" | "cyan";
  to?: string;
}) {
  const iconTone = {
    neutral: "text-[var(--text-muted)] bg-[var(--bg-subtle)] border-[var(--border-default)]",
    accent: "text-[var(--accent-text)] bg-[var(--accent-subtle)] border-[var(--accent-border)]",
    danger: "text-[var(--danger-text)] bg-[var(--danger-subtle)] border-[var(--danger-border)]",
    success: "text-[var(--success-text)] bg-[var(--success-subtle)] border-[var(--success-border)]",
    warning: "text-[var(--warning-text)] bg-[var(--warning-subtle)] border-[var(--warning-border)]",
    cyan: "text-[var(--cyan-text)] bg-[var(--cyan-subtle)] border-[var(--cyan-border)]",
  };
  const content = (
    <div className="flex h-full flex-col justify-between p-4">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11.5px] font-medium text-[var(--text-muted)]">{label}</span>
        {icon && (
          <span
            className={cn(
              "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border",
              iconTone[tone],
            )}
          >
            {icon}
          </span>
        )}
      </div>
      <div className="tabular-nums mt-2.5 text-[26px] font-semibold leading-none tracking-[-0.035em] text-[var(--text-primary)]">
        {value}
      </div>
      {subtext && (
        <p className="mt-2 text-[11px] leading-snug text-[var(--text-muted)]">{subtext}</p>
      )}
    </div>
  );
  if (to) {
    return (
      <Link to={to} className="rz-glass-interactive block rounded-[14px]">
        {content}
      </Link>
    );
  }
  return <Card variant="subtle" className="h-full">{content}</Card>;
}

/* -------------------------------------------------------------------------- */
/* Buttons                                                                    */
/* -------------------------------------------------------------------------- */

export function Button({
  children,
  variant = "primary",
  size = "md",
  loading = false,
  disabled,
  className,
  ...props
}: React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "secondary" | "ghost" | "danger" | "subtle";
  size?: "xs" | "sm" | "md" | "icon";
  loading?: boolean;
}) {
  const variants = {
    primary:
      "rz-btn-primary active:scale-[0.985]",
    secondary:
      "border border-[var(--border-default)] bg-[var(--bg-surface)]/90 text-[var(--text-primary)] shadow-[var(--shadow-xs)] hover:bg-[var(--bg-subtle)] hover:border-[var(--border-strong)] active:scale-[0.985]",
    subtle:
      "border border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[var(--accent-text)] hover:bg-[var(--accent-subtle-strong)] active:scale-[0.985]",
    ghost:
      "border border-transparent bg-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
    danger:
      "border border-[var(--danger-border)] bg-[var(--danger)] text-white shadow-[var(--shadow-xs)] hover:bg-[var(--danger-hover)] active:scale-[0.985]",
  };
  const sizes = {
    xs: "h-7 px-2.5 text-[11px] gap-1 rounded-lg",
    sm: "h-8 px-3 text-xs gap-1.5 rounded-[9px]",
    md: "h-9 px-3.5 text-[13px] gap-1.5 rounded-[10px]",
    icon: "h-8 w-8 p-0 rounded-[9px]",
  };
  return (
    <button
      {...props}
      disabled={disabled || loading}
      className={cn(
        "inline-flex shrink-0 cursor-pointer items-center justify-center font-medium whitespace-nowrap transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-55",
        variants[variant],
        sizes[size],
        className,
      )}
    >
      {loading && <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />}
      {children}
    </button>
  );
}

/* -------------------------------------------------------------------------- */
/* Form Controls                                                              */
/* -------------------------------------------------------------------------- */

const FIELD_CONTROL_BASE =
  "rounded-[9px] border border-[var(--border-default)] bg-[var(--bg-inset)] text-[var(--text-primary)] placeholder:text-[var(--text-faint)] transition-all duration-150 hover:border-[var(--border-strong)] focus:border-[var(--accent-bright)] focus:outline-none focus:ring-2 focus:ring-[var(--focus-ring)] disabled:cursor-not-allowed disabled:opacity-55";

const FIELD_BASE = `w-full ${FIELD_CONTROL_BASE}`;

export function Input({
  className,
  invalid,
  ...props
}: React.InputHTMLAttributes<HTMLInputElement> & { invalid?: boolean }) {
  return (
    <input
      {...props}
      className={cn(
        FIELD_BASE,
        "h-9 px-3 text-[13px]",
        invalid && "border-[var(--danger)] focus:border-[var(--danger)] focus:ring-[var(--danger-subtle)]",
        className,
      )}
    />
  );
}

export function SearchInput({
  value,
  onChange,
  placeholder = "Search...",
  ariaLabel,
  className,
  onClear,
}: {
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  ariaLabel?: string;
  className?: string;
  onClear?: () => void;
}) {
  return (
    <div className={cn("relative flex items-center", className)}>
      <Search
        className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-[var(--text-faint)]"
        aria-hidden="true"
      />
      <input
        type="search"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        aria-label={ariaLabel || placeholder}
        className={cn(FIELD_BASE, "h-8 pr-7 pl-8 text-xs")}
      />
      {value && (
        <button
          type="button"
          onClick={() => (onClear ? onClear() : onChange(""))}
          aria-label="Clear search"
          className="absolute right-1.5 rounded p-0.5 text-[var(--text-faint)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
        >
          <X className="h-3 w-3" />
        </button>
      )}
    </div>
  );
}

export function Textarea({
  className,
  ...props
}: React.TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return (
    <textarea
      {...props}
      className={cn(FIELD_BASE, "px-3 py-2 text-[13px] leading-relaxed", className)}
    />
  );
}

export function Select({
  className,
  children,
  fullWidth = true,
  compact = false,
  ...props
}: React.SelectHTMLAttributes<HTMLSelectElement> & {
  fullWidth?: boolean;
  compact?: boolean;
}) {
  return (
    <select
      {...props}
      className={cn(
        FIELD_CONTROL_BASE,
        "cursor-pointer pr-7",
        fullWidth ? "w-full" : "w-auto",
        compact ? "h-8 px-2.5 text-xs" : "h-9 px-2.5 text-[13px]",
        className,
      )}
    >
      {children}
    </select>
  );
}

export function FormField({
  label,
  htmlFor,
  hint,
  error,
  required,
  children,
  labelAction,
}: {
  label: string;
  htmlFor?: string;
  hint?: React.ReactNode;
  error?: string;
  required?: boolean;
  children: React.ReactNode;
  labelAction?: React.ReactNode;
}) {
  const autoId = useId();
  const targetId = htmlFor || autoId;
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <label
          htmlFor={targetId}
          className="block text-xs font-medium text-[var(--text-secondary)]"
        >
          {label}
          {required && <span className="ml-0.5 text-[var(--danger-text)]">*</span>}
        </label>
        {labelAction}
      </div>
      {children}
      {hint && !error && (
        <p className="text-[11px] leading-relaxed text-[var(--text-muted)]">{hint}</p>
      )}
      {error && (
        <p className="text-[11px] font-medium text-[var(--danger-text)]" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}

export function Switch({
  checked,
  onChange,
  disabled,
  label,
  description,
  id,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  label: React.ReactNode;
  description?: React.ReactNode;
  id?: string;
}) {
  const autoId = useId();
  const controlId = id || autoId;
  return (
    <div className="flex items-start justify-between gap-4">
      <label
        htmlFor={controlId}
        className={cn(
          "cursor-pointer select-none",
          disabled && "cursor-not-allowed opacity-60",
        )}
      >
        <span className="block text-[13px] font-medium text-[var(--text-primary)]">{label}</span>
        {description && (
          <span className="mt-0.5 block text-[11px] leading-relaxed text-[var(--text-muted)]">
            {description}
          </span>
        )}
      </label>
      <button
        id={controlId}
        type="button"
        role="switch"
        aria-checked={checked}
        disabled={disabled}
        onClick={() => onChange(!checked)}
        className={cn(
          "relative inline-flex h-[22px] w-10 shrink-0 cursor-pointer items-center rounded-full border transition-all duration-150 disabled:cursor-not-allowed disabled:opacity-50",
          checked
            ? "border-[var(--accent-bright)] bg-[var(--accent)] shadow-[0_0_12px_-2px_var(--accent-glow)]"
            : "border-[var(--border-strong)] bg-[var(--bg-subtle)]",
        )}
      >
        <span
          className={cn(
            "inline-block h-4 w-4 rounded-full bg-white shadow-xs transition-transform duration-150",
            checked ? "translate-x-[20px]" : "translate-x-[2px]",
          )}
        />
      </button>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Page Header, Breadcrumbs & Tabs                                            */
/* -------------------------------------------------------------------------- */

export interface BreadcrumbItem {
  label: string;
  to?: string;
}

export function Breadcrumbs({ items }: { items: BreadcrumbItem[] }) {
  return (
    <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1.5 text-xs">
      {items.map((item, idx) => {
        const isLast = idx === items.length - 1;
        return (
          <React.Fragment key={`${item.label}-${idx}`}>
            {idx > 0 && (
              <span className="text-[var(--text-faint)]" aria-hidden="true">
                /
              </span>
            )}
            {item.to && !isLast ? (
              <Link
                to={item.to}
                className="truncate text-[var(--text-muted)] transition-colors hover:text-[var(--text-primary)]"
              >
                {item.label}
              </Link>
            ) : (
              <span
                className={cn(
                  "truncate",
                  isLast ? "font-medium text-[var(--text-secondary)]" : "text-[var(--text-muted)]",
                )}
              >
                {item.label}
              </span>
            )}
          </React.Fragment>
        );
      })}
    </nav>
  );
}

export function PageHeader({
  title,
  description,
  eyebrow,
  breadcrumbs,
  badge,
  actions,
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  eyebrow?: string;
  breadcrumbs?: BreadcrumbItem[];
  badge?: React.ReactNode;
  actions?: React.ReactNode;
}) {
  return (
    <div className="space-y-1.5">
      {breadcrumbs && breadcrumbs.length > 0 && <Breadcrumbs items={breadcrumbs} />}
      {eyebrow && !breadcrumbs?.length && <div className="rz-eyebrow">{eyebrow}</div>}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h1 className="text-[22px] font-semibold leading-tight tracking-[-0.03em] text-[var(--text-primary)] sm:text-[24px]">
              {title}
            </h1>
            {badge}
          </div>
          {description && (
            <div className="mt-1 max-w-3xl text-[13px] leading-relaxed text-[var(--text-muted)]">
              {description}
            </div>
          )}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
    </div>
  );
}

export function Tabs<T extends string>({
  items,
  active,
  onChange,
  variant = "underline",
  ariaLabel = "Sections",
}: {
  items: Array<{ key: T; label: string; icon?: React.ReactNode; count?: number }>;
  active: T;
  onChange: (key: T) => void;
  variant?: "underline" | "segmented";
  ariaLabel?: string;
}) {
  const handleKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (e.key === "ArrowRight") {
      e.preventDefault();
      onChange(items[(idx + 1) % items.length].key);
    } else if (e.key === "ArrowLeft") {
      e.preventDefault();
      onChange(items[(idx - 1 + items.length) % items.length].key);
    }
  };

  if (variant === "segmented") {
    return (
      <div
        role="group"
        aria-label={ariaLabel}
        className="rz-glass-subtle inline-flex max-w-full items-center gap-0.5 overflow-x-auto rounded-[11px] p-1"
      >
        {items.map((item, idx) => {
          const isActive = item.key === active;
          return (
            <button
              key={item.key}
              type="button"
              aria-pressed={isActive}
              onClick={() => onChange(item.key)}
              onKeyDown={(e) => handleKeyDown(e, idx)}
              className={cn(
                "inline-flex cursor-pointer items-center gap-1.5 rounded-[8px] px-3 py-1.5 text-xs font-medium whitespace-nowrap transition-all duration-150",
                isActive
                  ? "rz-nav-active text-[var(--text-primary)]"
                  : "border border-transparent text-[var(--text-muted)] hover:text-[var(--text-primary)]",
              )}
            >
              {item.icon}
              <span>{item.label}</span>
              {typeof item.count === "number" && (
                <span className="tabular-nums rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.25 text-[10px] font-semibold text-[var(--text-muted)]">
                  {item.count}
                </span>
              )}
            </button>
          );
        })}
      </div>
    );
  }

  return (
    <div
      role="group"
      aria-label={ariaLabel}
      className="flex items-center gap-1 overflow-x-auto border-b border-[var(--border-default)]"
    >
      {items.map((item, idx) => {
        const isActive = item.key === active;
        return (
          <button
            key={item.key}
            type="button"
            aria-pressed={isActive}
            onClick={() => onChange(item.key)}
            onKeyDown={(e) => handleKeyDown(e, idx)}
            className={cn(
              "relative -mb-px inline-flex cursor-pointer items-center gap-1.5 px-3.5 py-2.5 text-[12.5px] font-medium whitespace-nowrap transition-colors duration-150",
              isActive
                ? "text-[var(--text-primary)]"
                : "text-[var(--text-muted)] hover:text-[var(--text-secondary)]",
            )}
          >
            {item.icon && (
              <span className={isActive ? "text-[var(--accent-text)]" : "text-[var(--text-faint)]"}>
                {item.icon}
              </span>
            )}
            <span>
              {item.label}
              {typeof item.count === "number" ? ` (${item.count})` : ""}
            </span>
            {isActive && (
              <span
                aria-hidden="true"
                className="absolute right-1.5 bottom-0 left-1.5 h-[2px] rounded-full"
                style={{ background: "var(--gradient-accent-line)" }}
              />
            )}
          </button>
        );
      })}
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* States: Skeletons, Loading, Empty, Errors, Notices                         */
/* -------------------------------------------------------------------------- */

export function Skeleton({ className }: { className?: string }) {
  return <div className={cn("rz-skeleton rounded-md", className)} aria-hidden="true" />;
}

export function SkeletonTable({ rows = 5 }: { rows?: number }) {
  return (
    <Card className="overflow-hidden" aria-busy="true">
      <div className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] px-4 py-2.5">
        <Skeleton className="h-3.5 w-48" />
      </div>
      <div className="divide-y divide-[var(--border-subtle)]">
        {Array.from({ length: rows }).map((_, i) => (
          <div key={i} className="flex items-center gap-4 px-4 py-3">
            <Skeleton className="h-5 w-16" />
            <Skeleton className="h-4 flex-1" />
            <Skeleton className="hidden h-4 w-28 sm:block" />
            <Skeleton className="hidden h-5 w-20 md:block" />
          </div>
        ))}
      </div>
    </Card>
  );
}

export function LoadingBlock({ label = "Loading..." }: { label?: string }) {
  return (
    <div
      className="rz-glass-subtle flex items-center justify-center gap-2.5 rounded-[14px] p-10 text-[13px] text-[var(--text-muted)]"
      role="status"
      aria-live="polite"
    >
      <RefreshCw className="h-4 w-4 animate-spin text-[var(--accent-text)]" aria-hidden="true" />
      <span>{label}</span>
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  compact = false,
}: {
  icon?: React.ReactNode;
  title: string;
  description: string;
  action?: React.ReactNode;
  compact?: boolean;
}) {
  return (
    <div
      className={cn(
        "rz-glass-subtle flex flex-col items-center justify-center rounded-[14px] border-dashed border-[var(--border-strong)] text-center",
        compact ? "px-6 py-8" : "px-6 py-12",
      )}
    >
      {icon && (
        <div className="mb-3 flex h-11 w-11 items-center justify-center rounded-xl border border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[var(--accent-text)] shadow-[var(--shadow-xs)]">
          {icon}
        </div>
      )}
      <h3 className="text-[14px] font-semibold tracking-[-0.01em] text-[var(--text-primary)]">{title}</h3>
      <p className="mt-1 max-w-md text-xs leading-relaxed text-[var(--text-muted)]">
        {description}
      </p>
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

export function AlertBanner({
  tone = "info",
  title,
  children,
  action,
}: {
  tone?: "info" | "success" | "warning" | "danger";
  title?: string;
  children: React.ReactNode;
  action?: React.ReactNode;
}) {
  const styles = {
    info: {
      wrap: "border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[var(--text-primary)]",
      icon: <Info className="h-4 w-4 shrink-0 text-[var(--accent-text)]" aria-hidden="true" />,
    },
    success: {
      wrap: "border-[var(--success-border)] bg-[var(--success-subtle)] text-[var(--success-text)]",
      icon: <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--success-text)]" aria-hidden="true" />,
    },
    warning: {
      wrap: "border-[var(--warning-border)] bg-[var(--warning-subtle)] text-[var(--warning-text)]",
      icon: <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--warning-text)]" aria-hidden="true" />,
    },
    danger: {
      wrap: "border-[var(--danger-border)] bg-[var(--danger-subtle)] text-[var(--danger-text)]",
      icon: <AlertCircle className="h-4 w-4 shrink-0 text-[var(--danger-text)]" aria-hidden="true" />,
    },
  };
  const cfg = styles[tone];
  return (
    <div
      className={cn(
        "flex items-start justify-between gap-3 rounded-[12px] border px-4 py-3 text-xs backdrop-blur-xs",
        cfg.wrap,
      )}
      role={tone === "danger" ? "alert" : "status"}
    >
      <div className="flex items-start gap-2.5">
        <div className="mt-0.5">{cfg.icon}</div>
        <div className="leading-relaxed">
          {title && <p className="font-semibold">{title}</p>}
          <div className={title ? "mt-0.5 opacity-95" : ""}>{children}</div>
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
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
    <AlertBanner
      tone="danger"
      title="Unable to complete request"
      action={
        onRetry ? (
          <Button size="xs" variant="secondary" onClick={onRetry}>
            <RotateCcw className="h-3 w-3" aria-hidden="true" />
            Retry
          </Button>
        ) : undefined
      }
    >
      {message}
    </AlertBanner>
  );
}

export function PermissionDeniedBanner({ message }: { message?: string }) {
  return (
    <div
      className="flex items-start gap-2.5 rounded-[12px] border border-[var(--warning-border)] bg-[var(--warning-subtle)] px-4 py-3 text-xs text-[var(--warning-text)] backdrop-blur-xs"
      role="alert"
    >
      <Lock className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div>
        <p className="font-semibold">Permission required</p>
        <p className="mt-0.5 opacity-95">
          {message || "The current workspace role does not allow this action."}
        </p>
      </div>
    </div>
  );
}

export function PartialCoverageBanner({ warnings }: { warnings: string[] }) {
  const [expanded, setExpanded] = useState(false);
  if (!warnings.length) return null;
  const visible = expanded ? warnings : warnings.slice(0, 3);
  return (
    <div className="rounded-[12px] border border-[var(--warning-border)] bg-[var(--warning-subtle)] px-4 py-3 text-xs text-[var(--warning-text)] backdrop-blur-xs">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-semibold">
          <ShieldAlert className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>Partial coverage &amp; scanner notices ({warnings.length})</span>
        </div>
        {warnings.length > 3 && (
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            className="text-[11px] font-medium underline underline-offset-2"
          >
            {expanded ? "Show less" : `Show all ${warnings.length}`}
          </button>
        )}
      </div>
      <ul className="mt-1.5 list-disc space-y-0.5 pl-6 opacity-95">
        {visible.map((w, idx) => (
          <li key={idx}>{w}</li>
        ))}
      </ul>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* Utility Widgets: CopyButton, Pagination, ChartCard, Modal, Dropdown        */
/* -------------------------------------------------------------------------- */

export function CopyButton({
  text,
  label = "Copy",
  copiedLabel = "Copied",
  className,
  size = "xs",
}: {
  text: string;
  label?: string;
  copiedLabel?: string;
  className?: string;
  size?: "xs" | "sm" | "icon";
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard API unavailable in non-secure contexts
    }
  };

  return (
    <button
      type="button"
      onClick={() => void handleCopy()}
      aria-label={copied ? copiedLabel : label}
      title={copied ? copiedLabel : label}
      className={cn(
        "inline-flex cursor-pointer items-center justify-center gap-1 rounded-md border border-[var(--border-default)] bg-[var(--bg-surface)] font-medium text-[var(--text-secondary)] transition-colors hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]",
        size === "icon" ? "h-7 w-7" : size === "sm" ? "h-8 px-2.5 text-xs" : "h-6 px-2 text-[11px]",
        copied && "border-[var(--success-border)] text-[var(--success-text)]",
        className,
      )}
    >
      {copied ? <Check className="h-3 w-3" aria-hidden="true" /> : <Copy className="h-3 w-3" aria-hidden="true" />}
      {size !== "icon" && <span>{copied ? copiedLabel : label}</span>}
    </button>
  );
}

export function Pagination({
  page,
  pageSize,
  total,
  onPageChange,
}: {
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
}) {
  const totalPages = Math.max(1, Math.ceil(total / pageSize));
  if (total <= pageSize && page === 1) return null;
  const start = total === 0 ? 0 : (page - 1) * pageSize + 1;
  const end = Math.min(total, page * pageSize);

  return (
    <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] px-4 py-2.5 text-xs text-[var(--text-muted)]">
      <span className="tabular-nums">
        Showing <strong className="font-medium text-[var(--text-primary)]">{start}–{end}</strong> of{" "}
        <strong className="font-medium text-[var(--text-primary)]">{total}</strong>
      </span>
      <div className="flex items-center gap-1.5">
        <Button
          size="xs"
          variant="secondary"
          disabled={page <= 1}
          onClick={() => onPageChange(page - 1)}
          aria-label="Previous page"
        >
          <ChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
          Prev
        </Button>
        <span className="tabular-nums px-2 text-[11px]">
          {page} / {totalPages}
        </span>
        <Button
          size="xs"
          variant="secondary"
          disabled={page >= totalPages}
          onClick={() => onPageChange(page + 1)}
          aria-label="Next page"
        >
          Next
          <ChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}

export function ChartCard({
  title,
  description,
  legend,
  actions,
  children,
  className,
}: {
  title: string;
  description?: string;
  legend?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <Card variant="glass" className={cn("flex flex-col overflow-hidden", className)}>
      <CardHeader title={title} description={description} actions={actions} className="relative z-10" />
      <div className="relative z-10 flex-1 p-5">{children}</div>
      {legend && (
        <div className="relative z-10 flex flex-wrap items-center gap-4 border-t border-[var(--border-subtle)] bg-[var(--bg-inset)]/60 px-5 py-2.5 text-[11px] text-[var(--text-muted)]">
          {legend}
        </div>
      )}
    </Card>
  );
}

export function Modal({
  open,
  onClose,
  title,
  description,
  size = "md",
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  size?: "sm" | "md" | "lg";
  children: React.ReactNode;
}) {
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const prevFocused = document.activeElement as HTMLElement | null;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    const frame = window.requestAnimationFrame(() => {
      const firstInput = panelRef.current?.querySelector<HTMLElement>(
        "input, select, textarea, button",
      );
      if (firstInput) firstInput.focus();
    });
    return () => {
      window.removeEventListener("keydown", onKey);
      window.cancelAnimationFrame(frame);
      prevFocused?.focus?.();
    };
  }, [open, onClose]);

  if (!open) return null;

  const sizes = {
    sm: "max-w-sm",
    md: "max-w-lg",
    lg: "max-w-2xl",
  };

  return (
    <div
      className="rz-fade-in fixed inset-0 z-50 flex items-center justify-center bg-[var(--bg-overlay)] p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label={title}
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={panelRef}
        className={cn(
          "rz-scale-in rz-glass-modal max-h-[90vh] w-full overflow-y-auto rounded-[16px]",
          sizes[size],
        )}
      >
        <div aria-hidden="true" className="rz-rim-line w-full" />
        <div className="flex items-start justify-between gap-3 border-b border-[var(--border-subtle)] px-5 py-4">
          <div className="min-w-0">
            <h2 className="text-[15.5px] font-semibold tracking-[-0.02em] text-[var(--text-primary)]">
              {title}
            </h2>
            {description && (
              <p className="mt-0.5 text-xs text-[var(--text-muted)]">{description}</p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="rounded-lg p-1 text-[var(--text-muted)] transition-colors hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function ConfirmDialog({
  open,
  onClose,
  onConfirm,
  title,
  description,
  confirmLabel = "Confirm",
  confirmVariant = "danger",
  isPending = false,
  confirmText,
}: {
  open: boolean;
  onClose: () => void;
  onConfirm: () => void;
  title: string;
  description: React.ReactNode;
  confirmLabel?: string;
  confirmVariant?: "danger" | "primary";
  isPending?: boolean;
  confirmText?: string;
}) {
  const [typed, setTyped] = useState("");
  useEffect(() => {
    if (!open) setTyped("");
  }, [open]);

  const canSubmit = !confirmText || typed === confirmText;
  return (
    <Modal open={open} onClose={onClose} title={title} size="sm">
      <div className="space-y-4 text-xs text-[var(--text-secondary)]">
        <div className="leading-relaxed">{description}</div>
        {confirmText && (
          <FormField
            label={`Type "${confirmText}" to confirm`}
            htmlFor="confirm-dialog-input"
          >
            <Input
              id="confirm-dialog-input"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              placeholder={confirmText}
              autoComplete="off"
            />
          </FormField>
        )}
        <div className="flex justify-end gap-2 pt-1">
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="button"
            variant={confirmVariant}
            size="sm"
            loading={isPending}
            disabled={!canSubmit}
            onClick={onConfirm}
          >
            {confirmLabel}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

export function DropdownMenu({
  trigger,
  children,
  align = "right",
  ariaLabel,
  className,
}: {
  trigger: (props: { open: boolean; toggle: () => void }) => React.ReactNode;
  children: (close: () => void) => React.ReactNode;
  align?: "left" | "right";
  ariaLabel?: string;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  return (
    <div ref={rootRef} className={cn("relative", className)}>
      {trigger({ open, toggle: () => setOpen((o) => !o) })}
      {open && (
        <div
          role="menu"
          aria-label={ariaLabel}
          className={cn(
            "rz-scale-in rz-glass-elevated absolute top-full z-40 mt-2 min-w-[210px] rounded-[12px] p-1.5",
            align === "right" ? "right-0" : "left-0",
          )}
        >
          {children(() => setOpen(false))}
        </div>
      )}
    </div>
  );
}

export function TrustPill({
  icon,
  label,
  tone = "neutral",
}: {
  icon?: React.ReactNode;
  label: string;
  tone?: "neutral" | "success" | "warning" | "cyan" | "accent";
}) {
  const tones = {
    neutral: "text-[var(--text-muted)]",
    success: "text-[var(--success-text)]",
    warning: "text-[var(--warning-text)]",
    cyan: "text-[var(--cyan-text)]",
    accent: "text-[var(--accent-text)]",
  };
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-[11px] font-medium", tones[tone])}>
      {icon || <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />}
      <span>{label}</span>
    </span>
  );
}

export function StatusSummaryIcon({ status }: { status: string }) {
  if (status === "ready" || status === "succeeded" || status === "verified") {
    return <CheckCircle2 className="h-4 w-4 text-[var(--success-text)]" aria-hidden="true" />;
  }
  if (status === "failed" || status === "error") {
    return <AlertCircle className="h-4 w-4 text-[var(--danger-text)]" aria-hidden="true" />;
  }
  if (status === "queued" || status === "running" || status === "indexing") {
    return <Clock className="h-4 w-4 text-[var(--cyan-text)]" aria-hidden="true" />;
  }
  return <ShieldOff className="h-4 w-4 text-[var(--text-muted)]" aria-hidden="true" />;
}

export function FilterChips({
  chips,
  onClearAll,
}: {
  chips: Array<{ key: string; label: string; onRemove: () => void }>;
  onClearAll?: () => void;
}) {
  const visible = useMemo(() => chips.filter((c) => Boolean(c.label)), [chips]);
  if (visible.length === 0) return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {visible.map((chip) => (
        <span
          key={chip.key}
          className="inline-flex items-center gap-1 rounded-md border border-[var(--accent-border)] bg-[var(--accent-subtle)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent-text)]"
        >
          <span>{chip.label}</span>
          <button
            type="button"
            onClick={chip.onRemove}
            aria-label={`Remove filter ${chip.label}`}
            className="rounded hover:opacity-75"
          >
            <X className="h-3 w-3" />
          </button>
        </span>
      ))}
      {onClearAll && visible.length > 1 && (
        <button
          type="button"
          onClick={onClearAll}
          className="px-1.5 text-[11px] font-medium text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:underline"
        >
          Clear all
        </button>
      )}
    </div>
  );
}
