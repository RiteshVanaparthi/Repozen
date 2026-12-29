import React from "react";
import { FolderGit2, GitBranch, HardDrive, Upload } from "lucide-react";
import { cn } from "../lib/utils";

/* -------------------------------------------------------------------------- */
/* SecurityPostureRing — Segmented radial visualization of REAL severity data */
/* Strictly derives segments from persisted FindingStats.by_severity counts.  */
/* Never invents an overall numeric security score.                           */
/* -------------------------------------------------------------------------- */

interface SeveritySegmentDef {
  key: "critical" | "high" | "medium" | "low" | "info";
  label: string;
  color: string;
  textColor: string;
}

const SEGMENTS: SeveritySegmentDef[] = [
  { key: "critical", label: "Critical", color: "var(--chart-rose)", textColor: "var(--sev-critical-text)" },
  { key: "high", label: "High", color: "var(--chart-orange)", textColor: "var(--sev-high-text)" },
  { key: "medium", label: "Medium", color: "var(--chart-amber)", textColor: "var(--sev-medium-text)" },
  { key: "low", label: "Low", color: "var(--chart-sky)", textColor: "var(--sev-low-text)" },
  { key: "info", label: "Info", color: "var(--chart-slate)", textColor: "var(--sev-info-text)" },
];

export function SecurityPostureRing({
  bySeverity,
  activeCount,
  repoCount,
  size = 188,
}: {
  bySeverity: Record<string, number>;
  activeCount: number;
  repoCount: number;
  size?: number;
}) {
  const strokeWidth = 12;
  const radius = (size - strokeWidth * 2 - 12) / 2;
  const cx = size / 2;
  const cy = size / 2;
  const circumference = 2 * Math.PI * radius;

  const counts = SEGMENTS.map((seg) => ({
    ...seg,
    count: bySeverity[seg.key] || 0,
  }));
  const totalInRing = counts.reduce((sum, item) => sum + item.count, 0);
  const nonZero = counts.filter((c) => c.count > 0);
  const gapPx = nonZero.length > 1 ? 4 : 0;

  let offset = 0;
  const arcData = nonZero.map((seg) => {
    const rawLen = (seg.count / Math.max(1, totalInRing)) * circumference;
    const drawLen =
      nonZero.length > 1
        ? Math.max(1, Math.min(rawLen, rawLen - gapPx))
        : Math.max(3, rawLen);
    const startOffset = offset;
    offset += rawLen;
    return { ...seg, drawLen, startOffset };
  });

  const centerSubLabel =
    repoCount === 0
      ? "awaiting repos"
      : activeCount === 0
        ? "no active issues"
        : activeCount === 1
          ? "active finding"
          : "active findings";

  const hasUrgent = (bySeverity.critical || 0) > 0 || (bySeverity.high || 0) > 0;
  const ringAccentColor =
    repoCount === 0
      ? "var(--border-strong)"
      : totalInRing === 0
        ? "var(--chart-emerald)"
        : hasUrgent
          ? "var(--chart-rose)"
          : "var(--chart-accent)";

  return (
    <div className="flex flex-col items-center gap-4 sm:flex-row sm:items-center sm:gap-6">
      <div
        className="relative shrink-0"
        style={{ width: size, height: size }}
        role="img"
        aria-label={
          totalInRing > 0
            ? `Severity distribution ring: ${nonZero.map((s) => `${s.count} ${s.label.toLowerCase()}`).join(", ")}`
            : repoCount === 0
              ? "No repositories connected yet"
              : "Zero active findings across tracked repositories"
        }
      >
        {/* Subtle ambient core glow matching real posture */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-6 rounded-full opacity-20 blur-xl"
          style={{ background: ringAccentColor }}
        />

        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="relative">
          {/* Outer precision reticle tick ring */}
          <circle
            cx={cx}
            cy={cy}
            r={radius + 11}
            fill="none"
            stroke="var(--border-subtle)"
            strokeWidth={1}
            strokeDasharray="2 7"
          />

          {/* Base frosted track */}
          <circle
            cx={cx}
            cy={cy}
            r={radius}
            fill="none"
            stroke="var(--border-default)"
            strokeOpacity={0.55}
            strokeWidth={strokeWidth}
          />

          {/* Empty state / zero-finding ring */}
          {totalInRing === 0 && repoCount > 0 && (
            <circle
              cx={cx}
              cy={cy}
              r={radius}
              fill="none"
              stroke="var(--chart-emerald)"
              strokeWidth={strokeWidth}
              strokeOpacity={0.75}
              strokeLinecap="round"
            />
          )}

          {/* Segmented severity arcs */}
          <g transform={`rotate(-90 ${cx} ${cy})`}>
            {arcData.map((arc) => (
              <circle
                key={arc.key}
                cx={cx}
                cy={cy}
                r={radius}
                fill="none"
                stroke={arc.color}
                strokeWidth={strokeWidth}
                strokeLinecap="round"
                strokeDasharray={`${arc.drawLen} ${circumference}`}
                strokeDashoffset={-arc.startOffset}
                className="transition-[stroke-dasharray,stroke-dashoffset] duration-300"
              />
            ))}
          </g>

          {/* Subtle inner ring */}
          <circle
            cx={cx}
            cy={cy}
            r={radius - 13}
            fill="none"
            stroke="var(--border-subtle)"
            strokeWidth={1}
          />
        </svg>

        {/* Center readout */}
        <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center text-center">
          <span className="tabular-nums text-[32px] font-semibold leading-none tracking-[-0.04em] text-[var(--text-primary)]">
            {activeCount}
          </span>
          <span className="mt-1.5 text-[10.5px] font-medium uppercase tracking-[0.08em] text-[var(--text-muted)]">
            {centerSubLabel}
          </span>
        </div>
      </div>

      {/* Compact proportional breakdown legend */}
      <div className="w-full min-w-0 flex-1 space-y-2">
        {counts.map((seg) => {
          const pct = totalInRing > 0 ? Math.round((seg.count / totalInRing) * 100) : 0;
          return (
            <div key={seg.key} className="space-y-1">
              <div className="flex items-center justify-between gap-2 text-xs">
                <span className="flex items-center gap-2 text-[var(--text-secondary)]">
                  <span
                    className="h-2 w-2 shrink-0 rounded-full"
                    style={{
                      backgroundColor: seg.count > 0 ? seg.color : "var(--border-strong)",
                    }}
                    aria-hidden="true"
                  />
                  <span>{seg.label}</span>
                </span>
                <span className="tabular-nums font-mono text-[11px] font-semibold text-[var(--text-primary)]">
                  {seg.count}
                  {totalInRing > 0 && seg.count > 0 && (
                    <span className="ml-1 font-normal text-[var(--text-faint)]">({pct}%)</span>
                  )}
                </span>
              </div>
              <div className="h-1 w-full overflow-hidden rounded-full bg-[var(--border-subtle)]">
                <div
                  className="h-full rounded-full transition-all duration-300"
                  style={{
                    width: seg.count > 0 ? `${Math.max(4, pct)}%` : "0%",
                    backgroundColor: seg.color,
                  }}
                />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* RepositoryEmblem — Consistent provider/repo visual identity                */
/* -------------------------------------------------------------------------- */

export function RepositoryEmblem({
  provider,
  name,
  size = "md",
  className,
}: {
  provider: string;
  name?: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}) {
  const p = provider.toLowerCase();
  const sizes = {
    sm: "h-7 w-7 rounded-lg",
    md: "h-9 w-9 rounded-[10px]",
    lg: "h-11 w-11 rounded-[12px]",
  };
  const iconSize = size === "lg" ? "h-5 w-5" : size === "sm" ? "h-3.5 w-3.5" : "h-4 w-4";

  const tone =
    p === "github"
      ? "border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[var(--accent-text)]"
      : p === "upload"
        ? "border-[var(--cyan-border)] bg-[var(--cyan-subtle)] text-[var(--cyan-text)]"
        : "border-[var(--border-strong)] bg-[var(--bg-subtle)] text-[var(--text-secondary)]";

  const icon =
    p === "github" ? (
      <GitBranch className={iconSize} aria-hidden="true" />
    ) : p === "upload" ? (
      <Upload className={iconSize} aria-hidden="true" />
    ) : p === "local" ? (
      <HardDrive className={iconSize} aria-hidden="true" />
    ) : (
      <FolderGit2 className={iconSize} aria-hidden="true" />
    );

  return (
    <span
      className={cn(
        "relative flex shrink-0 items-center justify-center border shadow-[var(--shadow-xs)]",
        sizes[size],
        tone,
        className,
      )}
      title={name ? `${name} (${provider})` : provider}
    >
      {icon}
    </span>
  );
}

/* -------------------------------------------------------------------------- */
/* ScanPipelineBar — Progress bar driven strictly by backend progress/status  */
/* -------------------------------------------------------------------------- */

const PIPELINE_STAGES = [
  { key: "queued", label: "Queued" },
  { key: "running", label: "Running" },
  { key: "done", label: "Complete" },
] as const;

export function ScanPipelineBar({
  status,
  progress,
  compact = false,
}: {
  status: string;
  progress: number;
  compact?: boolean;
}) {
  const normalized = status.toLowerCase();
  const safeProgress = Math.max(0, Math.min(100, Number.isFinite(progress) ? progress : 0));
  const barColor =
    normalized === "failed" || normalized === "error"
      ? "bg-[var(--danger)]"
      : normalized === "succeeded" || normalized === "ready"
        ? "bg-[var(--success)]"
        : normalized === "cancelled"
          ? "bg-[var(--sev-info)]"
          : "bg-gradient-to-r from-[var(--accent-bright)] to-[var(--cyan)]";

  const stageIndex =
    normalized === "queued"
      ? 0
      : normalized === "running" || normalized === "indexing"
        ? 1
        : 2;

  return (
    <div className={cn("space-y-1.5", compact && "space-y-1")}>
      {!compact && (
        <div className="flex items-center justify-between gap-2 text-[10px] font-medium uppercase tracking-[0.06em]">
          <div className="flex items-center gap-2">
            {PIPELINE_STAGES.map((stage, idx) => {
              const reached = idx <= stageIndex;
              const isTerminalError = idx === 2 && (normalized === "failed" || normalized === "cancelled");
              return (
                <span key={stage.key} className="inline-flex items-center gap-1.5">
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full",
                      isTerminalError
                        ? "bg-[var(--danger)]"
                        : reached
                          ? idx === 1 && (normalized === "running" || normalized === "indexing")
                            ? "bg-[var(--cyan)] animate-pulse"
                            : "bg-[var(--accent-bright)]"
                          : "bg-[var(--border-strong)]",
                    )}
                    aria-hidden="true"
                  />
                  <span
                    className={cn(
                      reached ? "text-[var(--text-secondary)]" : "text-[var(--text-faint)]",
                    )}
                  >
                    {idx === 2 && normalized === "failed"
                      ? "Failed"
                      : idx === 2 && normalized === "cancelled"
                        ? "Cancelled"
                        : stage.label}
                  </span>
                </span>
              );
            })}
          </div>
          <span className="tabular-nums font-mono text-[var(--cyan-text)]">{safeProgress}%</span>
        </div>
      )}
      <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--border-subtle)]">
        <div
          className={cn("h-full rounded-full transition-all duration-300", barColor)}
          style={{ width: `${safeProgress > 0 ? Math.max(4, safeProgress) : normalized === "running" || normalized === "indexing" ? 8 : 0}%` }}
        />
      </div>
    </div>
  );
}

/* -------------------------------------------------------------------------- */
/* TechMetaPill — Uniform monospace pill for SHAs, branches, rules, versions  */
/* -------------------------------------------------------------------------- */

export function TechMetaPill({
  icon,
  children,
  tone = "neutral",
  className,
}: {
  icon?: React.ReactNode;
  children: React.ReactNode;
  tone?: "neutral" | "accent" | "cyan";
  className?: string;
}) {
  const tones = {
    neutral: "border-[var(--border-default)] bg-[var(--bg-inset)] text-[var(--text-secondary)]",
    accent: "border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[var(--accent-text)]",
    cyan: "border-[var(--cyan-border)] bg-[var(--cyan-subtle)] text-[var(--cyan-text)]",
  };
  return (
    <span
      className={cn(
        "inline-flex max-w-full items-center gap-1 rounded-md border px-2 py-0.5 font-mono text-[11px] font-medium whitespace-nowrap",
        tones[tone],
        className,
      )}
    >
      {icon && <span className="shrink-0 opacity-85">{icon}</span>}
      <span className="truncate">{children}</span>
    </span>
  );
}

/* -------------------------------------------------------------------------- */
/* GlassChartTooltip — Liquid-glass custom tooltip for Recharts               */
/* -------------------------------------------------------------------------- */

export interface RechartsTooltipPayloadItem {
  name?: string;
  value?: number | string;
  color?: string;
  payload?: Record<string, unknown>;
}

export function GlassChartTooltip({
  active,
  payload,
  label,
  labelFormatter,
}: {
  active?: boolean;
  payload?: RechartsTooltipPayloadItem[];
  label?: string;
  labelFormatter?: (label: string | undefined, payload: RechartsTooltipPayloadItem[]) => string;
}) {
  if (!active || !payload || payload.length === 0) return null;
  const heading = labelFormatter ? labelFormatter(label, payload) : label;
  return (
    <div className="rz-glass-elevated min-w-[148px] rounded-[10px] px-3 py-2 text-xs">
      {heading && (
        <div className="mb-1.5 border-b border-[var(--border-subtle)] pb-1 font-medium text-[var(--text-primary)]">
          {heading}
        </div>
      )}
      <div className="space-y-1">
        {payload.map((entry, idx) => (
          <div key={`${entry.name}-${idx}`} className="flex items-center justify-between gap-4">
            <span className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: entry.color || "var(--chart-accent)" }}
                aria-hidden="true"
              />
              <span>{entry.name}</span>
            </span>
            <span className="tabular-nums font-mono font-semibold text-[var(--text-primary)]">
              {entry.value}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
