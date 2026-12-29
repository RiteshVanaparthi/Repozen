import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckSquare, ShieldAlert } from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type {
  FindingStats,
  FindingStatus,
  FindingSummary,
  Repository,
  User,
} from "../types/api";
import {
  Badge,
  Button,
  Card,
  CategoryBadge,
  EmptyState,
  ErrorBanner,
  FilterChips,
  GlassPanel,
  Input,
  PageHeader,
  Pagination,
  PriorityBadge,
  SearchInput,
  Select,
  SeverityBadge,
  SkeletonTable,
  StatusBadge,
} from "../components/ui";
import { useToast } from "../components/toast-context";
import { useMediaQuery } from "../lib/useMediaQuery";
import { cn, formatRelativeTime } from "../lib/utils";

const PAGE_SIZE = 50;

export function FindingsPage() {
  const { activeWorkspace, canWrite } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();
  const toast = useToast();
  const isDesktopTable = useMediaQuery("(min-width: 768px)", true);

  const [q, setQ] = useState("");
  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [repoFilter, setRepoFilter] = useState("");
  const [scannerFilter, setScannerFilter] = useState("");
  const [activeOnly, setActiveOnly] = useState(true);
  const [page, setPage] = useState(1);

  const [selected, setSelected] = useState<string[]>([]);
  const [bulkStatus, setBulkStatus] = useState<FindingStatus>("in_review");
  const [bulkAssignee, setBulkAssignee] = useState("");
  const [bulkNote, setBulkNote] = useState("");

  const findingsQuery = useQuery<{ items: FindingSummary[]; total: number }>({
    queryKey: [
      "findings",
      "list",
      wsId,
      q,
      severity,
      status,
      category,
      repoFilter,
      scannerFilter,
      activeOnly,
      page,
    ],
    queryFn: () => {
      const params = new URLSearchParams({
        page: String(page),
        page_size: String(PAGE_SIZE),
      });
      if (q) params.set("q", q);
      if (severity) params.set("severity", severity);
      if (status) params.set("status", status);
      if (category) params.set("category", category);
      if (scannerFilter) params.set("scanner", scannerFilter);
      if (activeOnly && !status) params.set("active_only", "true");
      if (repoFilter) {
        return apiFetch(`/repositories/${repoFilter}/findings?${params.toString()}`);
      }
      return apiFetch(`/workspaces/${wsId}/findings?${params.toString()}`);
    },
    enabled: Boolean(wsId),
  });

  const reposQuery = useQuery<{ items: Repository[] }>({
    queryKey: ["repositories", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/repositories`),
    enabled: Boolean(wsId),
  });

  const statsQuery = useQuery<FindingStats>({
    queryKey: ["findings", "stats", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/findings/stats`),
    enabled: Boolean(wsId),
  });

  const assigneesQuery = useQuery<{ items: (User & { role: string })[] }>({
    queryKey: ["assignees", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/assignees`),
    enabled: Boolean(wsId),
  });

  const bulkMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/workspaces/${wsId}/findings/bulk`, {
        method: "PATCH",
        body: JSON.stringify({
          finding_ids: selected,
          status: bulkStatus,
          assignee_id: bulkAssignee || undefined,
          note: bulkNote.trim() || undefined,
        }),
      }),
    onSuccess: () => {
      const count = selected.length;
      setSelected([]);
      setBulkNote("");
      queryClient.invalidateQueries({ queryKey: ["findings"] });
      toast.success("Findings updated", `${count} finding(s) moved to ${bulkStatus.replace(/_/g, " ")}.`);
    },
    onError: (err: unknown) =>
      toast.error("Bulk update failed", err instanceof Error ? err.message : undefined),
  });

  const scanners = useMemo(
    () => Object.keys(statsQuery.data?.by_scanner || {}).sort(),
    [statsQuery.data],
  );
  const repos = reposQuery.data?.items || [];

  const resetFilters = () => {
    setQ("");
    setSeverity("");
    setStatus("");
    setCategory("");
    setRepoFilter("");
    setScannerFilter("");
    setActiveOnly(true);
    setPage(1);
    setSelected([]);
  };

  if (findingsQuery.isLoading) {
    return (
      <div className="space-y-4">
        <PageHeader
          title="Findings Inbox"
          description="Unified dependency, secret, and static-analysis findings sorted by explainable priority."
        />
        <SkeletonTable rows={7} />
      </div>
    );
  }

  if (findingsQuery.error) {
    return <ErrorBanner error={findingsQuery.error} onRetry={() => void findingsQuery.refetch()} />;
  }

  const items = findingsQuery.data?.items || [];
  const total = findingsQuery.data?.total ?? 0;
  const allSelected = items.length > 0 && selected.length === items.length;

  function toggleOne(id: string) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  const activeChips = [
    q ? { key: "q", label: `Search: ${q}`, onRemove: () => { setQ(""); setPage(1); } } : null,
    severity
      ? { key: "sev", label: `Severity: ${severity}`, onRemove: () => { setSeverity(""); setPage(1); } }
      : null,
    category
      ? { key: "cat", label: `Category: ${category}`, onRemove: () => { setCategory(""); setPage(1); } }
      : null,
    status
      ? { key: "status", label: `Status: ${status.replace(/_/g, " ")}`, onRemove: () => { setStatus(""); setPage(1); } }
      : null,
    repoFilter
      ? {
          key: "repo",
          label: `Repo: ${repos.find((r) => r.id === repoFilter)?.name || "selected"}`,
          onRemove: () => { setRepoFilter(""); setPage(1); },
        }
      : null,
    scannerFilter
      ? { key: "scanner", label: `Scanner: ${scannerFilter}`, onRemove: () => { setScannerFilter(""); setPage(1); } }
      : null,
  ].filter((x): x is NonNullable<typeof x> => Boolean(x));

  const sevCounts = statsQuery.data?.by_severity || {};
  const quickSeverities: Array<{ key: string; label: string; dot: string; activeCls: string }> = [
    {
      key: "critical",
      label: "Critical",
      dot: "bg-[var(--sev-critical)]",
      activeCls: "border-[var(--sev-critical-border)] bg-[var(--sev-critical-bg)] text-[var(--sev-critical-text)]",
    },
    {
      key: "high",
      label: "High",
      dot: "bg-[var(--sev-high)]",
      activeCls: "border-[var(--sev-high-border)] bg-[var(--sev-high-bg)] text-[var(--sev-high-text)]",
    },
    {
      key: "medium",
      label: "Medium",
      dot: "bg-[var(--sev-medium)]",
      activeCls: "border-[var(--sev-medium-border)] bg-[var(--sev-medium-bg)] text-[var(--sev-medium-text)]",
    },
    {
      key: "low",
      label: "Low",
      dot: "bg-[var(--sev-low)]",
      activeCls: "border-[var(--sev-low-border)] bg-[var(--sev-low-bg)] text-[var(--sev-low-text)]",
    },
  ];

  return (
    <div className="space-y-4">
      <GlassPanel variant="primary" rim>
        <div className="relative z-10 p-5 sm:p-6">
          <PageHeader
            eyebrow="Security Analysis Center"
            title="Findings Inbox"
            description="Unified dependency, secret, and static-analysis findings ranked by explainable priority score."
            badge={
              <Badge tone="accent">
                <span className="tabular-nums">{total}</span> matching
              </Badge>
            }
          />

          {statsQuery.data && (
            <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-[var(--border-subtle)] pt-4">
              {quickSeverities.map((item) => {
                const count = sevCounts[item.key] || 0;
                const active = severity === item.key;
                return (
                  <button
                    key={item.key}
                    type="button"
                    aria-pressed={active}
                    onClick={() => {
                      setSeverity(active ? "" : item.key);
                      setPage(1);
                    }}
                    className={cn(
                      "inline-flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium transition-all",
                      active
                        ? item.activeCls
                        : "border-[var(--border-default)] bg-[var(--bg-inset)]/70 text-[var(--text-secondary)] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]",
                    )}
                  >
                    <span className={cn("h-2 w-2 rounded-full", item.dot)} aria-hidden="true" />
                    <span>{item.label}</span>
                    <span className="tabular-nums font-mono text-[11px] font-semibold">
                      {count}
                    </span>
                  </button>
                );
              })}
              <span className="ml-auto hidden text-[11px] text-[var(--text-faint)] sm:inline">
                <strong className="tabular-nums font-mono text-[var(--text-secondary)]">
                  {statsQuery.data.active}
                </strong>{" "}
                active ·{" "}
                <strong className="tabular-nums font-mono text-[var(--text-secondary)]">
                  {statsQuery.data.fixable}
                </strong>{" "}
                fixable
              </span>
            </div>
          )}
        </div>
      </GlassPanel>

      {/* Glass filter toolbar */}
      <Card variant="subtle" className="p-3.5">
        <div className="flex flex-wrap items-center gap-2">
          <SearchInput
            value={q}
            onChange={(val) => {
              setQ(val);
              setPage(1);
            }}
            placeholder="Search title, rule, package, or path..."
            ariaLabel="Search findings"
            className="min-w-[240px] flex-[2_1_260px]"
          />
          <Select
            value={severity}
            onChange={(e) => {
              setSeverity(e.target.value);
              setPage(1);
            }}
            aria-label="Filter severity"
            fullWidth={false}
            compact
            className="min-w-[128px]"
          >
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
            <option value="info">Info</option>
          </Select>
          <Select
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setPage(1);
            }}
            aria-label="Filter category"
            fullWidth={false}
            compact
            className="min-w-[132px]"
          >
            <option value="">All categories</option>
            <option value="dependency">Dependency</option>
            <option value="secret">Secret</option>
            <option value="sast">SAST</option>
          </Select>
          <Select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
            aria-label="Filter status"
            fullWidth={false}
            compact
            className="min-w-[132px]"
          >
            <option value="">Status (any)</option>
            <option value="open">Open</option>
            <option value="in_review">In Review</option>
            <option value="reopened">Reopened</option>
            <option value="accepted_risk">Accepted Risk</option>
            <option value="false_positive">False Positive</option>
            <option value="fixed">Fixed</option>
          </Select>
          {repos.length > 0 && (
            <Select
              value={repoFilter}
              onChange={(e) => {
                setRepoFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter repository"
              fullWidth={false}
              compact
              className="min-w-[144px] max-w-[200px]"
            >
              <option value="">All repositories</option>
              {repos.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.full_name}
                </option>
              ))}
            </Select>
          )}
          {scanners.length > 0 && (
            <Select
              value={scannerFilter}
              onChange={(e) => {
                setScannerFilter(e.target.value);
                setPage(1);
              }}
              aria-label="Filter scanner"
              fullWidth={false}
              compact
              className="min-w-[128px]"
            >
              <option value="">All scanners</option>
              {scanners.map((sc) => (
                <option key={sc} value={sc}>
                  {sc}
                </option>
              ))}
            </Select>
          )}
          <label className="flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] px-2.5 text-xs text-[var(--text-secondary)]">
            <input
              type="checkbox"
              checked={activeOnly}
              onChange={(e) => {
                setActiveOnly(e.target.checked);
                setPage(1);
              }}
              className="accent-[var(--accent)]"
            />
            <span className="whitespace-nowrap">Active only</span>
          </label>
        </div>

        {activeChips.length > 0 && (
          <div className="mt-2.5 border-t border-[var(--border-subtle)] pt-2.5">
            <FilterChips chips={activeChips} onClearAll={resetFilters} />
          </div>
        )}
      </Card>

      {/* Floating Liquid-Glass Bulk Triage Bar */}
      {selected.length > 0 && canWrite && (
        <GlassPanel
          variant="floating"
          rim
          className="sticky top-[74px] z-20 border-[var(--accent-border)]"
        >
          <div className="flex flex-wrap items-center gap-2 px-4 py-2.5 text-xs">
            <span className="inline-flex items-center gap-1.5 font-semibold text-[var(--accent-text)]">
              <CheckSquare className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="tabular-nums">{selected.length} selected</span>
            </span>
            <Select
              value={bulkStatus}
              onChange={(e) => setBulkStatus(e.target.value as FindingStatus)}
              aria-label="Bulk target status"
              fullWidth={false}
              compact
              className="min-w-[132px] bg-[var(--bg-surface)]"
            >
              <option value="open">Open</option>
              <option value="in_review">In Review</option>
              <option value="accepted_risk">Accepted Risk</option>
              <option value="false_positive">False Positive</option>
              <option value="fixed">Fixed</option>
            </Select>
            <Select
              value={bulkAssignee}
              onChange={(e) => setBulkAssignee(e.target.value)}
              aria-label="Bulk assignee"
              fullWidth={false}
              compact
              className="min-w-[140px] bg-[var(--bg-surface)]"
            >
              <option value="">Keep assignee</option>
              {(assigneesQuery.data?.items || []).map((u) => (
                <option key={u.id} value={u.id}>
                  {u.name || u.email}
                </option>
              ))}
            </Select>
            <Input
              value={bulkNote}
              onChange={(e) => setBulkNote(e.target.value)}
              placeholder="Triage note (optional)"
              aria-label="Bulk triage note"
              className="h-8 min-w-[160px] flex-1 bg-[var(--bg-surface)] text-xs"
            />
            <Button
              size="sm"
              loading={bulkMutation.isPending}
              onClick={() => bulkMutation.mutate()}
            >
              Apply bulk update
            </Button>
            <Button size="sm" variant="ghost" onClick={() => setSelected([])}>
              Clear
            </Button>
          </div>
        </GlassPanel>
      )}

      {items.length === 0 ? (
        <EmptyState
          icon={<ShieldAlert className="h-5 w-5" />}
          title="No findings match these filters"
          description="Try clearing filters or running a security scan on connected repositories."
          action={
            activeChips.length > 0 || !activeOnly ? (
              <Button size="sm" variant="secondary" onClick={resetFilters}>
                Reset filters
              </Button>
            ) : undefined
          }
        />
      ) : (
        <Card className="overflow-hidden">
          {isDesktopTable ? (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[740px] text-left text-xs">
              <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
                <tr>
                  {canWrite && (
                    <th className="w-9 px-2.5 py-2.5">
                      <input
                        type="checkbox"
                        aria-label="Select all findings"
                        checked={allSelected}
                        onChange={() =>
                          setSelected(allSelected ? [] : items.map((item) => item.id))
                        }
                        className="accent-[var(--accent)]"
                      />
                    </th>
                  )}
                  <th className="px-2.5 py-2.5">Severity</th>
                  <th className="px-2.5 py-2.5">Priority</th>
                  <th className="px-2.5 py-2.5">Finding</th>
                  <th className="px-2.5 py-2.5">Repository</th>
                  <th className="px-2.5 py-2.5">Category</th>
                  <th className="px-2.5 py-2.5">Status</th>
                  <th className="px-2.5 pr-4 py-2.5">Location</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {items.map((f) => {
                  const isChecked = selected.includes(f.id);
                  return (
                    <tr
                      key={f.id}
                      className={cn(
                        "transition-colors hover:bg-[var(--bg-subtle)]/50",
                        isChecked && "bg-[var(--accent-subtle)]/50",
                        f.severity === "critical" &&
                          "shadow-[inset_2px_0_0_var(--sev-critical)]",
                      )}
                    >
                      {canWrite && (
                        <td className="px-2.5 py-2.5">
                          <input
                            type="checkbox"
                            aria-label={`Select ${f.title}`}
                            checked={isChecked}
                            onChange={() => toggleOne(f.id)}
                            className="accent-[var(--accent)]"
                          />
                        </td>
                      )}
                      <td className="px-2.5 py-2.5">
                        <SeverityBadge severity={f.severity} />
                      </td>
                      <td className="px-2.5 py-2.5">
                        <PriorityBadge score={f.priority_score} />
                      </td>
                      <td className="max-w-[340px] px-2.5 py-2.5">
                        <Link
                          to={`/findings/${f.id}`}
                          className="font-medium text-[var(--text-primary)] hover:text-[var(--accent-text)] hover:underline"
                        >
                          {f.title}
                        </Link>
                        <div className="mt-0.5 flex flex-wrap items-center gap-1.5 font-mono text-[10px] text-[var(--text-faint)]">
                          <span>{f.scanner}</span>
                          <span>&middot;</span>
                          <span className="truncate max-w-[220px]">{f.rule_id}</span>
                          {f.fix_available && (
                            <span className="rounded bg-[var(--success-subtle)] px-1 text-[10px] font-sans font-medium text-[var(--success-text)]">
                              Fix available
                            </span>
                          )}
                        </div>
                      </td>
                      <td className="px-2.5 py-2.5">
                        <Link
                          to={`/repositories/${f.repository_id}`}
                          title={f.repository_name}
                          className="block max-w-[144px] truncate text-[var(--text-secondary)] hover:text-[var(--accent-text)] hover:underline"
                        >
                          {f.repository_name}
                        </Link>
                      </td>
                      <td className="px-2.5 py-2.5">
                        <CategoryBadge category={f.category} />
                      </td>
                      <td className="px-2.5 py-2.5">
                        <StatusBadge status={f.status} />
                      </td>
                      <td className="px-2.5 pr-4 py-2.5 font-mono text-[11px] text-[var(--text-muted)]">
                        <div
                          className="max-w-[168px] truncate"
                          title={`${f.path || f.package_name || ""}${f.start_line ? `:${f.start_line}` : ""}`}
                        >
                          {f.path || f.package_name || "—"}
                          {f.start_line ? `:${f.start_line}` : ""}
                        </div>
                        <div className="mt-0.5 font-sans text-[10px] text-[var(--text-faint)]">
                          {formatRelativeTime(f.updated_at)}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          ) : (
          <div className="divide-y divide-[var(--border-subtle)]">
            {items.map((f) => (
              <div
                key={f.id}
                className={cn(
                  "space-y-2 p-3.5 text-xs",
                  f.severity === "critical" &&
                    "shadow-[inset_3px_0_0_var(--sev-critical)]",
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <SeverityBadge severity={f.severity} compact />
                    <PriorityBadge score={f.priority_score} />
                    <CategoryBadge category={f.category} />
                  </div>
                  {canWrite && (
                    <input
                      type="checkbox"
                      aria-label={`Select ${f.title}`}
                      checked={selected.includes(f.id)}
                      onChange={() => toggleOne(f.id)}
                      className="mt-0.5 accent-[var(--accent)]"
                    />
                  )}
                </div>
                <Link
                  to={`/findings/${f.id}`}
                  className="block text-[13px] font-medium leading-snug text-[var(--text-primary)] hover:text-[var(--accent-text)]"
                >
                  {f.title}
                </Link>
                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-muted)]">
                  <span className="truncate">{f.repository_name}</span>
                  <StatusBadge status={f.status} />
                </div>
                {(f.path || f.package_name) && (
                  <div className="truncate font-mono text-[11px] text-[var(--text-faint)]">
                    {f.path || f.package_name}
                    {f.start_line ? `:${f.start_line}` : ""}
                  </div>
                )}
              </div>
            ))}
          </div>
          )}

          <Pagination
            page={page}
            pageSize={PAGE_SIZE}
            total={total}
            onPageChange={(next) => {
              setPage(next);
              setSelected([]);
            }}
          />
        </Card>
      )}
    </div>
  );
}
