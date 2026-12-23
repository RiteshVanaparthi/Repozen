import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  ArrowUpRight,
  FolderGit2,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Table2,
  Wrench,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { FindingStats, Job, Repository, TrendPoint } from "../types/api";
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  LoadingBlock,
  SeverityBadge,
  StatusBadge,
} from "../components/ui";
import { formatDate } from "../lib/utils";

export function DashboardPage() {
  const { activeWorkspace, canWrite } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();
  const [tableView, setTableView] = useState(false);
  const [retryError, setRetryError] = useState("");

  const retryJobMutation = useMutation({
    mutationFn: (jobId: string) =>
      apiFetch<Job>(`/jobs/${jobId}/retry`, { method: "POST" }),
    onMutate: () => setRetryError(""),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["jobs", wsId] }),
    onError: (error: unknown) =>
      setRetryError(error instanceof Error ? error.message : "Could not retry this job."),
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
    queryFn: () => apiFetch(`/workspaces/${wsId}/jobs?page_size=5`),
    enabled: Boolean(wsId),
  });

  if (!wsId) {
    return (
      <EmptyState
        title="No workspace available"
        description="Create or select a workspace from the sidebar to view repository intelligence and findings."
      />
    );
  }

  if (statsQuery.isLoading || reposQuery.isLoading) {
    return <LoadingBlock label="Loading workspace telemetry..." />;
  }

  if (statsQuery.error || reposQuery.error) {
    return (
      <ErrorBanner
        error={statsQuery.error || reposQuery.error}
        onRetry={() => {
          statsQuery.refetch();
          reposQuery.refetch();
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
  const hasPriorityFindings = criticalFindings + highFindings > 0;
  const isRefreshing = [
    statsQuery,
    reposQuery,
    trendsQuery,
    jobsQuery,
  ].some((query) => query.isFetching);

  const severityRows = ["critical", "high", "medium", "low", "info"].map((sev) => ({
    severity: sev,
    count: stats.by_severity[sev] || 0,
  }));

  const refreshDashboard = () => {
    void Promise.all([
      statsQuery.refetch(),
      reposQuery.refetch(),
      trendsQuery.refetch(),
      jobsQuery.refetch(),
    ]);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Workspace Overview</h1>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Persisted findings, scan coverage, and repository health for {activeWorkspace?.name}.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Button
            size="sm"
            variant="secondary"
            onClick={refreshDashboard}
            disabled={isRefreshing}
            aria-label="Refresh dashboard data"
          >
            <RefreshCw className={`h-3.5 w-3.5${isRefreshing ? " animate-spin" : ""}`} />
            <span>{isRefreshing ? "Refreshing..." : "Refresh"}</span>
          </Button>
          <Button size="sm" variant="secondary" onClick={() => setTableView((v) => !v)}>
            <Table2 className="h-3.5 w-3.5" />
            <span>{tableView ? "Chart view" : "Table view"}</span>
          </Button>
          <Link to="/repositories">
            <Button size="sm">Manage repositories</Button>
          </Link>
        </div>
      </div>

      <section
        aria-label="Security summary"
        className="relative isolate overflow-hidden rounded-xl border border-indigo-200/80 bg-gradient-to-br from-white via-indigo-50 to-violet-100/70 p-5 shadow-sm dark:border-indigo-400/15 dark:from-slate-900 dark:via-indigo-950/50 dark:to-slate-900 sm:p-6"
      >
        <div
          aria-hidden="true"
          className="pointer-events-none absolute -right-10 -top-20 h-52 w-52 rounded-full bg-indigo-400/10 blur-3xl"
        />
        <div className="relative flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="flex items-start gap-4">
            <div
              className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-xl ${
                hasPriorityFindings
                  ? "bg-rose-100 text-rose-600 dark:bg-rose-500/15 dark:text-rose-300"
                  : "bg-emerald-100 text-emerald-600 dark:bg-emerald-500/15 dark:text-emerald-300"
              }`}
            >
              {hasPriorityFindings ? (
                <ShieldAlert className="h-5 w-5" aria-hidden="true" />
              ) : (
                <ShieldCheck className="h-5 w-5" aria-hidden="true" />
              )}
            </div>
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold">Security snapshot</h2>
                <span
                  className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${
                    hasPriorityFindings
                      ? "bg-rose-100 text-rose-700 dark:bg-rose-500/15 dark:text-rose-300"
                      : "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-300"
                  }`}
                >
                  {hasPriorityFindings ? "Review recommended" : "No urgent findings"}
                </span>
              </div>
              <p className="mt-1 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
                {hasPriorityFindings
                  ? `${criticalFindings} critical · ${highFindings} high findings need attention.`
                  : "No critical or high severity findings reported."}
                <span className="mt-0.5 block text-slate-500 dark:text-slate-400">
                  {stats.active} active findings across {repos.length}{" "}
                  {repos.length === 1 ? "repository" : "repositories"}.
                </span>
              </p>
            </div>
          </div>
          <Link to="/findings" className="shrink-0">
            <Button size="sm" className="w-full sm:w-auto">
              Review findings
              <ArrowUpRight className="h-3.5 w-3.5" aria-hidden="true" />
            </Button>
          </Link>
        </div>
      </section>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Card className="border-t-2 border-t-indigo-500 p-4 transition-shadow hover:shadow-md">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Repositories</span>
            <FolderGit2 className="h-4 w-4 text-indigo-500" />
          </div>
          <div className="mt-2 text-2xl font-bold">{repos.length}</div>
          <p className="mt-1 text-[11px] text-slate-500">
            {repos.filter((r) => r.status === "ready").length} indexed &amp; ready
          </p>
        </Card>

        <Card className="border-t-2 border-t-rose-500 p-4 transition-shadow hover:shadow-md">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Active Findings</span>
            <ShieldAlert className="h-4 w-4 text-rose-500" />
          </div>
          <div className="mt-2 text-2xl font-bold">{stats.active}</div>
          <p className="mt-1 text-[11px] text-slate-500">
            {stats.by_severity.critical || 0} critical &middot; {stats.by_severity.high || 0} high
          </p>
        </Card>

        <Card className="border-t-2 border-t-emerald-500 p-4 transition-shadow hover:shadow-md">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Fixable Active</span>
            <Wrench className="h-4 w-4 text-emerald-500" />
          </div>
          <div className="mt-2 text-2xl font-bold">{stats.fixable}</div>
          <p className="mt-1 text-[11px] text-slate-500">
            Findings with known patched dependency versions
          </p>
        </Card>

        <Card className="border-t-2 border-t-sky-500 p-4 transition-shadow hover:shadow-md">
          <div className="flex items-center justify-between text-xs text-slate-500 dark:text-slate-400">
            <span>Mean Time to Fix</span>
          </div>
          <div className="mt-2 text-2xl font-bold">
            {stats.mean_time_to_fix_hours !== null ? `${stats.mean_time_to_fix_hours}h` : "—"}
          </div>
          <p className="mt-1 text-[11px] text-slate-500">
            {stats.total} total historical findings tracked
          </p>
        </Card>
      </div>

      {repos.length === 0 ? (
        <EmptyState
          icon={<FolderGit2 className="h-8 w-8" />}
          title="No repositories connected yet"
          description="Upload a ZIP archive or connect a GitHub repository to index symbols, inspect dependencies, and scan for secrets and code issues."
          action={
            <Link to="/repositories">
              <Button>Add your first repository</Button>
            </Link>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
          <Card className="p-4">
            <h2 className="mb-3 text-sm font-semibold">Findings by Severity</h2>
            {tableView ? (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800">
                    <th className="py-2 font-medium">Severity</th>
                    <th className="py-2 text-right font-medium">Count</th>
                  </tr>
                </thead>
                <tbody>
                  {severityRows.map((row) => (
                    <tr key={row.severity} className="border-b border-slate-100 dark:border-slate-800/60">
                      <td className="py-2">
                        <SeverityBadge severity={row.severity} />
                      </td>
                      <td className="py-2 text-right font-mono">{row.count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={severityRows}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.25} />
                    <XAxis dataKey="severity" tick={{ fontSize: 11 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="count" fill="#6366f1" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </Card>

          <Card className="p-4">
            <h2 className="mb-3 text-sm font-semibold">Scan Activity Trends</h2>
            {trendsQuery.isLoading ? (
              <p className="py-12 text-center text-xs text-slate-500" role="status">
                Loading scan activity...
              </p>
            ) : trendsQuery.error ? (
              <ErrorBanner error={trendsQuery.error} onRetry={() => trendsQuery.refetch()} />
            ) : trends.length === 0 ? (
              <p className="py-12 text-center text-xs text-slate-500">
                Run scans on your repositories to observe new vs resolved finding trends.
              </p>
            ) : tableView ? (
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-slate-200 dark:border-slate-800">
                    <th className="py-2">Repository</th>
                    <th className="py-2 text-right">New</th>
                    <th className="py-2 text-right">Fixed</th>
                  </tr>
                </thead>
                <tbody>
                  {trends.map((t) => (
                    <tr key={t.scan_id} className="border-b border-slate-100 dark:border-slate-800/60">
                      <td className="py-2">{t.repository_name}</td>
                      <td className="py-2 text-right font-mono text-rose-500">{t.new_findings}</td>
                      <td className="py-2 text-right font-mono text-emerald-500">{t.fixed_findings}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <div className="h-56 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trends}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#334155" opacity={0.25} />
                    <XAxis dataKey="repository_name" tick={{ fontSize: 10 }} />
                    <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Line type="monotone" dataKey="new_findings" name="New" stroke="#f43f5e" strokeWidth={2} />
                    <Line type="monotone" dataKey="fixed_findings" name="Fixed" stroke="#10b981" strokeWidth={2} />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            )}
          </Card>
        </div>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card className="p-4">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-sm font-semibold">Repositories by Active Findings</h2>
            <Link to="/findings" className="text-xs text-indigo-500 hover:underline">
              Open inbox
            </Link>
          </div>
          {stats.by_repository.length === 0 ? (
            <p className="text-xs text-slate-500">No active findings across repositories.</p>
          ) : (
            <ul className="divide-y divide-slate-200 text-xs dark:divide-slate-800">
              {stats.by_repository.slice(0, 6).map((item) => (
                <li key={item.repository_id} className="flex items-center justify-between py-2">
                  <Link
                    to={`/repositories/${item.repository_id}`}
                    className="font-medium text-indigo-600 hover:underline dark:text-indigo-400"
                  >
                    {item.repository_name}
                  </Link>
                  <span className="font-mono font-semibold">{item.findings}</span>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="p-4">
          <h2 className="mb-3 text-sm font-semibold">Recent Background Jobs</h2>
          {retryError && <p className="mb-2 text-xs text-rose-600" role="alert">{retryError}</p>}
          {jobsQuery.isLoading ? (
            <p className="py-4 text-xs text-slate-500" role="status">
              Loading recent jobs...
            </p>
          ) : jobsQuery.error ? (
            <ErrorBanner error={jobsQuery.error} onRetry={() => jobsQuery.refetch()} />
          ) : jobs.length === 0 ? (
            <p className="text-xs text-slate-500">No indexing or scan jobs recorded yet.</p>
          ) : (
            <ul className="divide-y divide-slate-200 text-xs dark:divide-slate-800">
              {jobs.map((job) => (
                <li key={job.id} className="flex items-center justify-between gap-2 py-2">
                  <div className="min-w-0">
                    <p className="truncate font-medium">
                      {job.type.replace(/_/g, " ")} &middot; {job.message}
                    </p>
                    <p className="text-[11px] text-slate-500">{formatDate(job.created_at)}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusBadge status={job.status} />
                    {canWrite && job.status === "failed" && (
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={retryJobMutation.isPending}
                        aria-label={`Retry ${job.type.replace(/_/g, " ")} job`}
                        onClick={() => retryJobMutation.mutate(job.id)}
                      >
                        Retry
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </div>
  );
}
