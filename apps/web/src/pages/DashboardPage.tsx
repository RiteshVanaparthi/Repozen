import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  ArrowUpRight,
  BarChart3,
  Clock,
  FolderGit2,
  GitCommit,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Table2,
  Wrench,
  XCircle,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { FindingStats, Job, Repository, TrendPoint } from "../types/api";
import {
  Button,
  Card,
  CardHeader,
  ChartCard,
  EmptyState,
  ErrorBanner,
  GlassPanel,
  SeverityBadge,
  Skeleton,
  StatusBadge,
} from "../components/ui";
import {
  GlassChartTooltip,
  RepositoryEmblem,
  ScanPipelineBar,
  SecurityPostureRing,
} from "../components/SecurityVisuals";
import { useToast } from "../components/toast-context";
import { cn, formatRelativeTime, formatShortDate, shortSha } from "../lib/utils";

const SEVERITY_COLORS: Record<string, string> = {
  critical: "var(--chart-rose)",
  high: "var(--chart-orange)",
  medium: "var(--chart-amber)",
  low: "var(--chart-sky)",
  info: "var(--chart-slate)",
};

const CATEGORY_COLORS: Record<string, string> = {
  dependency: "var(--chart-accent)",
  secret: "var(--chart-amber)",
  sast: "var(--chart-cyan)",
  other: "var(--chart-slate)",
};

function DashboardSkeleton() {
  return (
    <div className="space-y-5" aria-busy="true">
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <Skeleton className="h-[268px] rounded-[16px] xl:col-span-7" />
        <Skeleton className="h-[268px] rounded-[16px] xl:col-span-5" />
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Skeleton className="h-80 rounded-[16px] lg:col-span-7" />
        <Skeleton className="h-80 rounded-[16px] lg:col-span-5" />
      </div>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Skeleton className="h-64 rounded-[16px] lg:col-span-5" />
        <Skeleton className="h-64 rounded-[16px] lg:col-span-7" />
      </div>
    </div>
  );
}

export function DashboardPage() {
  const { activeWorkspace, canWrite } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();
  const toast = useToast();
  const [tableView, setTableView] = useState(false);
  const [retryError, setRetryError] = useState("");

  const retryJobMutation = useMutation({
    mutationFn: (jobId: string) =>
      apiFetch<Job>(`/jobs/${jobId}/retry`, { method: "POST" }),
    onMutate: () => setRetryError(""),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["jobs", wsId] });
      toast.success("Job retry queued");
    },
    onError: (error: unknown) =>
      setRetryError(error instanceof Error ? error.message : "Could not retry this job."),
  });

  const cancelJobMutation = useMutation({
    mutationFn: (jobId: string) =>
      apiFetch<Job>(`/jobs/${jobId}/cancel`, { method: "POST" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["jobs", wsId] });
      toast.info("Cancellation requested");
    },
    onError: (error: unknown) =>
      setRetryError(error instanceof Error ? error.message : "Could not cancel this job."),
  });

  const statsQuery = useQuery<FindingStats>({
    queryKey: ["findings", "stats", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/findings/stats`),
    enabled: Boolean(wsId),
  });

  const reposQuery = useQuery<{ items: Repository[] }>({
    queryKey: ["repositories", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/repositories`),
    enabled: Boolean(wsId),
  });

  const trendsQuery = useQuery<{ items: TrendPoint[] }>({
    queryKey: ["trends", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/trends?limit=15`),
    enabled: Boolean(wsId),
  });

  const jobsQuery = useQuery<{ items: Job[] }>({
    queryKey: ["jobs", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/jobs?page_size=6`),
    enabled: Boolean(wsId),
  });

  const severityRows = useMemo(() => {
    const bySev = statsQuery.data?.by_severity || {};
    return ["critical", "high", "medium", "low", "info"].map((sev) => ({
      severity: sev,
      label: sev.charAt(0).toUpperCase() + sev.slice(1),
      count: bySev[sev] || 0,
      fill: SEVERITY_COLORS[sev],
    }));
  }, [statsQuery.data]);

  const categoryRows = useMemo(() => {
    const byCat = statsQuery.data?.by_category || {};
    return Object.entries(byCat)
      .filter(([, count]) => count > 0)
      .map(([category, count]) => ({
        category,
        label: category === "sast" ? "SAST" : category.charAt(0).toUpperCase() + category.slice(1),
        count,
        fill: CATEGORY_COLORS[category] || "var(--chart-slate)",
      }))
      .sort((a, b) => b.count - a.count);
  }, [statsQuery.data]);

  const trendChartData = useMemo(() => {
    return (trendsQuery.data?.items || []).map((point) => ({
      ...point,
      label: `${point.repository_name.split("/").pop() || point.repository_name} (${shortSha(point.commit_sha, 6)})`,
      dateLabel: formatShortDate(point.created_at),
    }));
  }, [trendsQuery.data]);

  const repoById = useMemo(() => {
    const map = new Map<string, Repository>();
    for (const r of reposQuery.data?.items || []) map.set(r.id, r);
    return map;
  }, [reposQuery.data]);

  if (!wsId) {
    return (
      <EmptyState
        icon={<FolderGit2 className="h-5 w-5" />}
        title="No workspace available"
        description="Create or select a workspace from the sidebar to view repository intelligence and findings."
      />
    );
  }

  if (statsQuery.isLoading || reposQuery.isLoading) {
    return <DashboardSkeleton />;
  }

  if (statsQuery.error || reposQuery.error) {
    return (
      <ErrorBanner
        error={statsQuery.error || reposQuery.error}
        onRetry={() => {
          void statsQuery.refetch();
          void reposQuery.refetch();
        }}
      />
    );
  }

  const stats = statsQuery.data!;
  const repos = reposQuery.data?.items || [];
  const trends = trendsQuery.data?.items || [];
  const jobs = jobsQuery.data?.items || [];
  const criticalFindings = stats.by_severity.critical || 0;
  const highFindings = stats.by_severity.high || 0;
  const readyRepos = repos.filter((r) => r.status === "ready" || r.status === "scanned").length;
  const indexingRepos = repos.filter((r) => r.status === "indexing").length;
  const activeJobsCount = jobs.filter((j) => j.status === "queued" || j.status === "running").length;
  const hasPriorityFindings = criticalFindings + highFindings > 0;
  const maxRepoFindings = Math.max(1, ...stats.by_repository.map((item) => item.findings));
  const isRefreshing = [statsQuery, reposQuery, trendsQuery, jobsQuery].some((q) => q.isFetching);
  const failedJobsCount = jobs.filter((j) => j.status === "failed").length;
  const totalCatCount = Math.max(
    1,
    categoryRows.reduce((sum, item) => sum + item.count, 0),
  );

  const refreshDashboard = () => {
    void Promise.all([
      statsQuery.refetch(),
      reposQuery.refetch(),
      trendsQuery.refetch(),
      jobsQuery.refetch(),
    ]);
  };

  return (
    <div className="space-y-5">
      {/* Asymmetric Security Intelligence Command Hero */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <GlassPanel variant="primary" rim className="flex flex-col justify-between xl:col-span-7">
          <div className="relative z-10 flex h-full flex-col justify-between p-5 sm:p-6">
            {/* Top title & actions */}
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="rz-eyebrow flex items-center gap-2">
                  <span
                    className={cn(
                      "h-1.5 w-1.5 rounded-full",
                      activeJobsCount > 0 ? "bg-[var(--cyan)] animate-pulse" : "bg-[var(--accent-bright)]",
                    )}
                    aria-hidden="true"
                  />
                  <span>Security Command Center</span>
                </div>
                <h1 className="mt-1.5 text-[24px] font-semibold leading-tight tracking-[-0.035em] text-[var(--text-primary)] sm:text-[28px]">
                  Workspace Overview
                </h1>
                <p className="mt-1 max-w-xl text-[13px] leading-relaxed text-[var(--text-muted)]">
                  Live repository telemetry, persisted findings, and scan provenance for{" "}
                  <span className="font-medium text-[var(--text-secondary)]">
                    {activeWorkspace?.name}
                  </span>
                  .
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={refreshDashboard}
                  disabled={isRefreshing}
                  aria-label="Refresh dashboard data"
                >
                  <RefreshCw
                    className={cn("h-3.5 w-3.5", isRefreshing && "animate-spin")}
                    aria-hidden="true"
                  />
                  <span>{isRefreshing ? "Refreshing..." : "Refresh"}</span>
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => setTableView((v) => !v)}
                >
                  {tableView ? (
                    <>
                      <BarChart3 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Chart view</span>
                    </>
                  ) : (
                    <>
                      <Table2 className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Table view</span>
                    </>
                  )}
                </Button>
              </div>
            </div>

            {/* Security Summary Status Strip (strictly persisted data) */}
            <section
              aria-label="Security summary"
              className={cn(
                "mt-5 flex flex-col gap-3 rounded-[12px] border px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between",
                hasPriorityFindings
                  ? "border-[var(--sev-critical-border)] bg-[var(--sev-critical-bg)]"
                  : "border-[var(--success-border)] bg-[var(--success-subtle)]",
              )}
            >
              <div className="flex items-start gap-3">
                <span
                  className={cn(
                    "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-[10px] border bg-[var(--bg-surface)]/85",
                    hasPriorityFindings
                      ? "border-[var(--sev-critical-border)] text-[var(--sev-critical-text)]"
                      : "border-[var(--success-border)] text-[var(--success-text)]",
                  )}
                >
                  {hasPriorityFindings ? (
                    <ShieldAlert className="h-4.5 w-4.5" aria-hidden="true" />
                  ) : (
                    <ShieldCheck className="h-4.5 w-4.5" aria-hidden="true" />
                  )}
                </span>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-[13px] font-semibold text-[var(--text-primary)]">
                      Security snapshot
                    </h2>
                    <span
                      className={cn(
                        "rounded-md border bg-[var(--bg-surface)]/85 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider",
                        hasPriorityFindings
                          ? "border-[var(--sev-critical-border)] text-[var(--sev-critical-text)]"
                          : "border-[var(--success-border)] text-[var(--success-text)]",
                      )}
                    >
                      {hasPriorityFindings ? "Review recommended" : "No urgent findings"}
                    </span>
                    {failedJobsCount > 0 && (
                      <span className="rounded-md border border-[var(--warning-border)] bg-[var(--bg-surface)]/85 px-2 py-0.5 text-[10px] font-semibold text-[var(--warning-text)]">
                        {failedJobsCount} failed {failedJobsCount === 1 ? "job" : "jobs"}
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-xs text-[var(--text-secondary)]">
                    {hasPriorityFindings
                      ? `${criticalFindings} critical · ${highFindings} high findings need attention.`
                      : "No critical or high severity findings reported."}{" "}
                    <span className="text-[var(--text-muted)]">
                      {stats.active} active across {repos.length}{" "}
                      {repos.length === 1 ? "repository" : "repositories"}.
                    </span>
                  </p>
                </div>
              </div>
              <div className="flex shrink-0 items-center gap-2">
                <Link to="/findings">
                  <Button size="sm" variant={hasPriorityFindings ? "primary" : "secondary"}>
                    <span>Review findings</span>
                    <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
                  </Button>
                </Link>
              </div>
            </section>

            {/* Editorial Hairline Telemetry Strip (replaces 4 generic boxes) */}
            <div className="mt-5 grid grid-cols-2 divide-[var(--border-subtle)] border-t border-[var(--border-subtle)] pt-4 sm:grid-cols-4 sm:divide-x">
              <Link to="/repositories" className="group flex flex-col justify-start pr-3 pb-3 sm:pb-0">
                <div className="flex items-center gap-1.5 text-[11px] font-medium whitespace-nowrap text-[var(--text-muted)]">
                  <FolderGit2 className="h-3.5 w-3.5 shrink-0 text-[var(--accent-text)]" aria-hidden="true" />
                  <span>Repositories</span>
                </div>
                <div className="mt-2">
                  <div className="tabular-nums text-[24px] font-semibold leading-none tracking-[-0.03em] text-[var(--text-primary)] transition-colors group-hover:text-[var(--accent-text)]">
                    {repos.length}
                  </div>
                  <div className="mt-1.5 text-[11px] text-[var(--text-faint)]">
                    {indexingRepos > 0
                      ? `${readyRepos} ready · ${indexingRepos} indexing`
                      : `${readyRepos} indexed & ready`}
                  </div>
                </div>
              </Link>

              <Link to="/findings" className="group flex flex-col justify-start pl-3 pb-3 sm:px-4 sm:pb-0">
                <div className="flex items-center gap-1.5 text-[11px] font-medium whitespace-nowrap text-[var(--text-muted)]">
                  <ShieldAlert
                    className={cn(
                      "h-3.5 w-3.5 shrink-0",
                      hasPriorityFindings ? "text-[var(--sev-critical-text)]" : "text-[var(--text-faint)]",
                    )}
                    aria-hidden="true"
                  />
                  <span>Active Findings</span>
                </div>
                <div className="mt-2">
                  <div className="tabular-nums text-[24px] font-semibold leading-none tracking-[-0.03em] text-[var(--text-primary)] transition-colors group-hover:text-[var(--accent-text)]">
                    {stats.active}
                  </div>
                  <div className="mt-1.5 text-[11px] text-[var(--text-faint)]">
                    <strong className="font-semibold text-[var(--sev-critical-text)]">
                      {criticalFindings}
                    </strong>{" "}
                    crit ·{" "}
                    <strong className="font-semibold text-[var(--sev-high-text)]">
                      {highFindings}
                    </strong>{" "}
                    high
                  </div>
                </div>
              </Link>

              <div className="flex flex-col justify-start pr-3 pt-3 sm:px-4 sm:pt-0">
                <div className="flex items-center gap-1.5 text-[11px] font-medium whitespace-nowrap text-[var(--text-muted)]">
                  <Wrench className="h-3.5 w-3.5 shrink-0 text-[var(--success-text)]" aria-hidden="true" />
                  <span>Fixable Active</span>
                </div>
                <div className="mt-2">
                  <div className="tabular-nums text-[24px] font-semibold leading-none tracking-[-0.03em] text-[var(--text-primary)]">
                    {stats.fixable}
                  </div>
                  <div className="mt-1.5 text-[11px] text-[var(--text-faint)]">
                    Patched version known
                  </div>
                </div>
              </div>

              <div className="flex flex-col justify-start pl-3 pt-3 sm:pl-4 sm:pt-0">
                <div className="flex items-center gap-1.5 text-[11px] font-medium whitespace-nowrap text-[var(--text-muted)]">
                  <Clock className="h-3.5 w-3.5 shrink-0 text-[var(--cyan-text)]" aria-hidden="true" />
                  <span>Mean Time to Fix</span>
                </div>
                <div className="mt-2">
                  <div className="tabular-nums text-[24px] font-semibold leading-none tracking-[-0.03em] text-[var(--text-primary)]">
                    {stats.mean_time_to_fix_hours !== null ? `${stats.mean_time_to_fix_hours}h` : "—"}
                  </div>
                  <div className="mt-1.5 text-[11px] text-[var(--text-faint)]">
                    {stats.total} total tracked
                  </div>
                </div>
              </div>
            </div>
          </div>
        </GlassPanel>

        {/* Signature Repozen Security Posture Composition Panel */}
        <GlassPanel variant="primary" rim className="flex flex-col justify-between xl:col-span-5">
          <div className="relative z-10 flex items-center justify-between border-b border-[var(--border-subtle)] px-5 py-3.5">
            <div>
              <h2 className="text-[13.5px] font-semibold tracking-[-0.015em] text-[var(--text-primary)]">
                Severity Composition
              </h2>
              <p className="mt-0.5 text-[11px] text-[var(--text-muted)]">
                Actual persisted findings breakdown — no synthetic score
              </p>
            </div>
            <Link to="/repositories">
              <Button size="xs" variant="subtle">
                <span>Repositories</span>
                <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
              </Button>
            </Link>
          </div>
          <div className="relative z-10 flex flex-1 items-center p-5">
            <SecurityPostureRing
              bySeverity={stats.by_severity}
              activeCount={stats.active}
              repoCount={repos.length}
              size={182}
            />
          </div>
        </GlassPanel>
      </div>

      {/* Main Analytics Grid (Asymmetric) */}
      {repos.length === 0 ? (
        <EmptyState
          icon={<FolderGit2 className="h-5 w-5" />}
          title="No repositories connected yet"
          description="Upload a ZIP archive or connect a GitHub repository to index symbols, map dependencies, and scan for secrets and code issues."
          action={
            <Link to="/repositories">
              <Button>Add first repository</Button>
            </Link>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          <ChartCard
            title="Scan Activity Trends"
            description="New vs resolved findings across recent repository scans"
            className="lg:col-span-7"
            legend={
              trends.length > 0 ? (
                <>
                  <span className="inline-flex items-center gap-1.5">
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: "var(--chart-rose)" }}
                      aria-hidden="true"
                    />
                    <span>New findings</span>
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ backgroundColor: "var(--chart-emerald)" }}
                      aria-hidden="true"
                    />
                    <span>Fixed findings</span>
                  </span>
                </>
              ) : undefined
            }
          >
            {trendsQuery.isLoading ? (
              <div className="flex h-60 items-center justify-center">
                <p className="text-xs text-[var(--text-muted)]" role="status">
                  Loading scan activity...
                </p>
              </div>
            ) : trendsQuery.error ? (
              <ErrorBanner error={trendsQuery.error} onRetry={() => void trendsQuery.refetch()} />
            ) : trends.length === 0 ? (
              <div className="bg-tech-grid flex h-60 flex-col items-center justify-center rounded-[12px] border border-dashed border-[var(--border-default)] text-center">
                <GitCommit className="mb-2 h-5 w-5 text-[var(--cyan-text)]" aria-hidden="true" />
                <p className="text-xs font-medium text-[var(--text-secondary)]">
                  No scan trend history yet
                </p>
                <p className="mt-1 max-w-xs text-[11px] text-[var(--text-muted)]">
                  Run scans on connected repositories to observe new vs resolved finding trends.
                </p>
              </div>
            ) : tableView ? (
              <div className="max-h-60 overflow-auto rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
                    <tr>
                      <th className="px-3 py-2 font-medium">Repository</th>
                      <th className="px-3 py-2 font-medium">Commit</th>
                      <th className="px-3 py-2 text-right font-medium">New</th>
                      <th className="px-3 py-2 text-right font-medium">Fixed</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {trends.map((t) => (
                      <tr key={t.scan_id} className="hover:bg-[var(--bg-subtle)]/40">
                        <td className="px-3 py-2 font-medium">{t.repository_name}</td>
                        <td className="px-3 py-2 font-mono text-[11px] text-[var(--cyan-text)]">
                          {shortSha(t.commit_sha, 8)}
                        </td>
                        <td className="tabular-nums px-3 py-2 text-right font-mono text-[var(--sev-critical-text)]">
                          {t.new_findings}
                        </td>
                        <td className="tabular-nums px-3 py-2 text-right font-mono text-[var(--success-text)]">
                          {t.fixed_findings}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="h-60 w-full min-w-0">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart
                    data={trendChartData}
                    margin={{ top: 10, right: 12, left: -18, bottom: 0 }}
                  >
                    <defs>
                      <linearGradient id="rzTrendNew" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="var(--chart-rose)" stopOpacity={0.28} />
                        <stop offset="100%" stopColor="var(--chart-rose)" stopOpacity={0.0} />
                      </linearGradient>
                      <linearGradient id="rzTrendFixed" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="var(--chart-emerald)" stopOpacity={0.28} />
                        <stop offset="100%" stopColor="var(--chart-emerald)" stopOpacity={0.0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid
                      strokeDasharray="3 4"
                      vertical={false}
                      stroke="var(--chart-grid)"
                    />
                    <XAxis
                      dataKey="dateLabel"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 11, fill: "var(--chart-axis)" }}
                    />
                    <YAxis
                      allowDecimals={false}
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 11, fill: "var(--chart-axis)" }}
                    />
                    <Tooltip
                      content={
                        <GlassChartTooltip
                          labelFormatter={(_v, payload) =>
                            String(payload?.[0]?.payload?.label || "")
                          }
                        />
                      }
                    />
                    <Area
                      type="monotone"
                      dataKey="new_findings"
                      name="New"
                      stroke="var(--chart-rose)"
                      strokeWidth={2.2}
                      fill="url(#rzTrendNew)"
                      dot={
                        trends.length <= 2
                          ? { r: 5, fill: "var(--chart-rose)", stroke: "var(--bg-surface)", strokeWidth: 2 }
                          : false
                      }
                      activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--bg-surface)" }}
                      isAnimationActive={false}
                    />
                    <Area
                      type="monotone"
                      dataKey="fixed_findings"
                      name="Fixed"
                      stroke="var(--chart-emerald)"
                      strokeWidth={2.2}
                      fill="url(#rzTrendFixed)"
                      dot={
                        trends.length <= 2
                          ? { r: 5, fill: "var(--chart-emerald)", stroke: "var(--bg-surface)", strokeWidth: 2 }
                          : false
                      }
                      activeDot={{ r: 5, strokeWidth: 2, stroke: "var(--bg-surface)" }}
                      isAnimationActive={false}
                    />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            )}
          </ChartCard>

          <ChartCard
            title="Findings by Severity"
            description="Count of tracked findings per severity tier"
            className="lg:col-span-5"
            legend={severityRows.map((row) => (
              <span key={row.severity} className="inline-flex items-center gap-1.5">
                <span
                  className="h-2 w-2 rounded-full"
                  style={{ backgroundColor: row.fill }}
                  aria-hidden="true"
                />
                <span>{row.label}</span>
                <span className="tabular-nums font-mono font-semibold text-[var(--text-secondary)]">
                  {row.count}
                </span>
              </span>
            ))}
          >
            {tableView ? (
              <div className="overflow-auto rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-surface)]">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] uppercase tracking-wider text-[var(--text-muted)]">
                    <tr>
                      <th className="px-3 py-2 font-medium">Severity</th>
                      <th className="px-3 py-2 text-right font-medium">Count</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {severityRows.map((row) => (
                      <tr key={row.severity} className="hover:bg-[var(--bg-subtle)]/40">
                        <td className="px-3 py-2">
                          <SeverityBadge severity={row.severity} />
                        </td>
                        <td className="tabular-nums px-3 py-2 text-right font-mono font-medium">
                          {row.count}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : (
              <div className="h-60 w-full min-w-0">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    data={severityRows}
                    margin={{ top: 10, right: 8, left: -18, bottom: 0 }}
                  >
                    <CartesianGrid
                      strokeDasharray="3 4"
                      vertical={false}
                      stroke="var(--chart-grid)"
                    />
                    <XAxis
                      dataKey="label"
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 11, fill: "var(--chart-axis)" }}
                    />
                    <YAxis
                      allowDecimals={false}
                      axisLine={false}
                      tickLine={false}
                      tick={{ fontSize: 11, fill: "var(--chart-axis)" }}
                    />
                    <Tooltip
                      cursor={{ fill: "var(--accent-subtle)", radius: 6 }}
                      content={<GlassChartTooltip />}
                    />
                    <Bar
                      dataKey="count"
                      name="Findings"
                      radius={[7, 7, 2, 2]}
                      maxBarSize={42}
                      isAnimationActive={false}
                    >
                      {severityRows.map((entry) => (
                        <Cell key={entry.severity} fill={entry.fill} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </ChartCard>
        </div>
      )}

      {/* Scanner Category Composition Strip */}
      {repos.length > 0 && categoryRows.length > 0 && (
        <Card variant="subtle" className="p-5">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Activity className="h-4 w-4 text-[var(--accent-text)]" aria-hidden="true" />
              <h2 className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--text-primary)]">
                Findings by Scanner Category
              </h2>
            </div>
            <span className="text-[11px] text-[var(--text-muted)]">
              <strong className="tabular-nums font-mono text-[var(--text-secondary)]">
                {stats.total}
              </strong>{" "}
              total across{" "}
              <strong className="tabular-nums font-mono text-[var(--text-secondary)]">
                {Object.keys(stats.by_scanner || {}).length}
              </strong>{" "}
              {Object.keys(stats.by_scanner || {}).length === 1 ? "scanner" : "scanners"}
            </span>
          </div>
          <div className="flex h-3 w-full gap-1 overflow-hidden rounded-full bg-[var(--bg-inset)] p-0.5">
            {categoryRows.map((row) => (
              <div
                key={row.category}
                className="h-full rounded-full transition-all duration-300"
                style={{
                  width: `${(row.count / totalCatCount) * 100}%`,
                  backgroundColor: row.fill,
                }}
                title={`${row.label}: ${row.count}`}
              />
            ))}
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-2 text-xs">
            {categoryRows.map((row) => {
              const pct = Math.round((row.count / totalCatCount) * 100);
              return (
                <div key={row.category} className="flex items-center gap-2">
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: row.fill }}
                    aria-hidden="true"
                  />
                  <span className="font-medium text-[var(--text-secondary)]">{row.label}</span>
                  <span className="tabular-nums font-mono font-semibold text-[var(--text-primary)]">
                    {row.count}
                  </span>
                  <span className="tabular-nums text-[11px] text-[var(--text-faint)]">({pct}%)</span>
                </div>
              );
            })}
          </div>
        </Card>
      )}

      {/* Exposure Ranking + Live Operations Split */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <Card className="overflow-hidden lg:col-span-5">
          <CardHeader
            title="Repositories by Active Findings"
            description="Ranked by unresolved exposure"
            actions={
              <Link
                to="/findings"
                className="inline-flex items-center gap-1 text-xs font-medium text-[var(--accent-text)] hover:underline"
              >
                Open inbox
                <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
              </Link>
            }
          />
          {stats.by_repository.length === 0 ? (
            <div className="px-5 py-10 text-center text-xs text-[var(--text-muted)]">
              No active findings across repositories.
            </div>
          ) : (
            <ul className="divide-y divide-[var(--border-subtle)] text-xs">
              {stats.by_repository.slice(0, 6).map((item) => {
                const widthPct = Math.max(4, Math.round((item.findings / maxRepoFindings) * 100));
                const repoMeta = repoById.get(item.repository_id);
                return (
                  <li
                    key={item.repository_id}
                    className="flex items-center gap-3 px-5 py-3 transition-colors hover:bg-[var(--bg-subtle)]/45"
                  >
                    <RepositoryEmblem
                      provider={repoMeta?.provider || "repository"}
                      name={item.repository_name}
                      size="sm"
                    />
                    <div className="min-w-0 flex-1">
                      <Link
                        to={`/repositories/${item.repository_id}`}
                        className="block truncate font-medium text-[var(--text-primary)] hover:text-[var(--accent-text)] hover:underline"
                      >
                        {item.repository_name}
                      </Link>
                      <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                        <div
                          className="h-full rounded-full"
                          style={{
                            width: `${widthPct}%`,
                            background:
                              "linear-gradient(90deg, var(--sev-critical) 0%, var(--sev-high) 100%)",
                          }}
                        />
                      </div>
                    </div>
                    <span className="tabular-nums w-8 text-right font-mono text-[13px] font-semibold text-[var(--text-primary)]">
                      {item.findings}
                    </span>
                  </li>
                );
              })}
            </ul>
          )}
        </Card>

        <Card className="overflow-hidden lg:col-span-7">
          <CardHeader
            title="Recent Background Jobs"
            description="Latest indexing, scan, and remediation verification pipelines"
            actions={
              activeJobsCount > 0 ? (
                <span className="inline-flex items-center gap-1.5 rounded-full border border-[var(--cyan-border)] bg-[var(--cyan-subtle)] px-2.5 py-0.5 text-[10.5px] font-semibold text-[var(--cyan-text)]">
                  <span className="h-1.5 w-1.5 rounded-full bg-[var(--cyan)] animate-pulse" aria-hidden="true" />
                  {activeJobsCount} active
                </span>
              ) : undefined
            }
          />
          {retryError && (
            <p
              className="border-b border-[var(--danger-border)] bg-[var(--danger-subtle)] px-5 py-2.5 text-xs text-[var(--danger-text)]"
              role="alert"
            >
              {retryError}
            </p>
          )}
          {jobsQuery.isLoading ? (
            <div className="px-5 py-10 text-center text-xs text-[var(--text-muted)]" role="status">
              Loading recent jobs...
            </div>
          ) : jobsQuery.error ? (
            <div className="p-4">
              <ErrorBanner error={jobsQuery.error} onRetry={() => void jobsQuery.refetch()} />
            </div>
          ) : jobs.length === 0 ? (
            <div className="px-5 py-10 text-center text-xs text-[var(--text-muted)]">
              No indexing or scan jobs recorded yet.
            </div>
          ) : (
            <ul className="divide-y divide-[var(--border-subtle)] text-xs">
              {jobs.map((job) => (
                <li
                  key={job.id}
                  className="px-5 py-3 transition-colors hover:bg-[var(--bg-subtle)]/40"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium capitalize text-[var(--text-primary)]">
                        {job.type.replace(/_/g, " ")}
                        {job.message && (
                          <span className="font-normal normal-case text-[var(--text-muted)]">
                            {" · "}
                            {job.message}
                          </span>
                        )}
                      </p>
                      <p className="mt-0.5 text-[11px] text-[var(--text-faint)]">
                        {formatRelativeTime(job.created_at)}
                        {job.error && (
                          <span className="ml-1.5 text-[var(--danger-text)]">{job.error}</span>
                        )}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-center gap-1.5">
                      <StatusBadge status={job.status} />
                      {canWrite && job.status === "failed" && (
                        <Button
                          size="xs"
                          variant="secondary"
                          disabled={retryJobMutation.isPending}
                          aria-label={`Retry ${job.type.replace(/_/g, " ")} job`}
                          onClick={() => retryJobMutation.mutate(job.id)}
                        >
                          <RotateCcw className="h-3 w-3" aria-hidden="true" />
                          <span>Retry</span>
                        </Button>
                      )}
                      {canWrite && (job.status === "queued" || job.status === "running") && (
                        <Button
                          size="xs"
                          variant="ghost"
                          disabled={cancelJobMutation.isPending}
                          aria-label={`Cancel ${job.type.replace(/_/g, " ")} job`}
                          onClick={() => cancelJobMutation.mutate(job.id)}
                        >
                          <XCircle className="h-3.5 w-3.5" aria-hidden="true" />
                        </Button>
                      )}
                    </div>
                  </div>
                  {(job.status === "running" || job.status === "queued") && (
                    <div className="mt-2.5">
                      <ScanPipelineBar status={job.status} progress={job.progress} />
                    </div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
