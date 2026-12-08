import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { FindingStatus, FindingSummary, User } from "../types/api";
import {
  Button,
  Card,
  CategoryBadge,
  EmptyState,
  ErrorBanner,
  LoadingBlock,
  PriorityBadge,
  SeverityBadge,
  StatusBadge,
} from "../components/ui";

export function FindingsPage() {
  const { activeWorkspace, canWrite } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();

  const [q, setQ] = useState("");
  const [severity, setSeverity] = useState("");
  const [status, setStatus] = useState("");
  const [category, setCategory] = useState("");
  const [activeOnly, setActiveOnly] = useState(true);
  const [selected, setSelected] = useState<string[]>([]);
  const [bulkStatus, setBulkStatus] = useState<FindingStatus>("in_review");
  const [bulkAssignee, setBulkAssignee] = useState("");
  const [bulkNote, setBulkNote] = useState("");

  const findingsQuery = useQuery<{ items: FindingSummary[]; total: number }>({
    queryKey: ["findings", "list", wsId, q, severity, status, category, activeOnly],
    queryFn: () => {
      const params = new URLSearchParams({ page_size: "100" });
      if (q) params.set("q", q);
      if (severity) params.set("severity", severity);
      if (status) params.set("status", status);
      if (category) params.set("category", category);
      if (activeOnly && !status) params.set("active_only", "true");
      return apiFetch(`/workspaces/${wsId}/findings?${params.toString()}`);
    },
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
          note: bulkNote || undefined,
        }),
      }),
    onSuccess: () => {
      setSelected([]);
      setBulkNote("");
      queryClient.invalidateQueries({ queryKey: ["findings"] });
    },
  });

  if (findingsQuery.isLoading) return <LoadingBlock label="Loading findings inbox..." />;
  if (findingsQuery.error) {
    return <ErrorBanner error={findingsQuery.error} onRetry={() => findingsQuery.refetch()} />;
  }

  const items = findingsQuery.data?.items || [];
  const allSelected = items.length > 0 && selected.length === items.length;

  function toggleOne(id: string) {
    setSelected((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Findings Inbox</h1>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Unified dependency, secret, and static-analysis findings sorted by explainable priority.
          </p>
        </div>
        <span className="text-xs text-slate-500">{findingsQuery.data?.total ?? 0} matching</span>
      </div>

      {/* Filters */}
      <Card className="flex flex-wrap items-center gap-2 p-3 text-xs">
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search title, rule, package, or path..."
          aria-label="Search findings"
          className="min-w-52 flex-1 rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
        />
        <select
          value={severity}
          onChange={(e) => setSeverity(e.target.value)}
          aria-label="Filter severity"
          className="rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
        >
          <option value="">All severities</option>
          <option value="critical">Critical</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
        <select
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          aria-label="Filter category"
          className="rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
        >
          <option value="">All categories</option>
          <option value="dependency">Dependency</option>
          <option value="secret">Secret</option>
          <option value="sast">SAST</option>
        </select>
        <select
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          aria-label="Filter status"
          className="rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
        >
          <option value="">Status (any)</option>
          <option value="open">Open</option>
          <option value="in_review">In Review</option>
          <option value="reopened">Reopened</option>
          <option value="accepted_risk">Accepted Risk</option>
          <option value="false_positive">False Positive</option>
          <option value="fixed">Fixed</option>
        </select>
        <label className="flex items-center gap-1.5 px-1">
          <input
            type="checkbox"
            checked={activeOnly}
            onChange={(e) => setActiveOnly(e.target.checked)}
          />
          <span>Active only</span>
        </label>
      </Card>

      {selected.length > 0 && canWrite && (
        <Card className="flex flex-wrap items-center gap-2 border-indigo-500/40 bg-indigo-500/5 p-3 text-xs">
          <span className="font-semibold">{selected.length} selected</span>
          <select
            value={bulkStatus}
            onChange={(e) => setBulkStatus(e.target.value as FindingStatus)}
            className="rounded border border-slate-300 bg-white px-2 py-1 dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="open">Open</option>
            <option value="in_review">In Review</option>
            <option value="accepted_risk">Accepted Risk</option>
            <option value="false_positive">False Positive</option>
            <option value="fixed">Fixed</option>
          </select>
          <select
            value={bulkAssignee}
            onChange={(e) => setBulkAssignee(e.target.value)}
            className="rounded border border-slate-300 bg-white px-2 py-1 dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="">Keep assignee</option>
            {(assigneesQuery.data?.items || []).map((u) => (
              <option key={u.id} value={u.id}>
                {u.name || u.email}
              </option>
            ))}
          </select>
          <input
            value={bulkNote}
            onChange={(e) => setBulkNote(e.target.value)}
            placeholder="Triage note (optional)"
            className="rounded border border-slate-300 bg-white px-2 py-1 dark:border-slate-700 dark:bg-slate-950"
          />
          <Button size="sm" onClick={() => bulkMutation.mutate()} disabled={bulkMutation.isPending}>
            Apply bulk update
          </Button>
        </Card>
      )}

      {items.length === 0 ? (
        <EmptyState
          icon={<ShieldAlert className="h-8 w-8" />}
          title="No findings match these filters"
          description="Try clearing filters or running a security scan on your repositories."
        />
      ) : (
        <Card className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/80">
              <tr>
                {canWrite && (
                  <th className="w-8 px-3 py-2.5">
                    <input
                      type="checkbox"
                      aria-label="Select all findings"
                      checked={allSelected}
                      onChange={() =>
                        setSelected(allSelected ? [] : items.map((item) => item.id))
                      }
                    />
                  </th>
                )}
                <th className="px-3 py-2.5">Severity</th>
                <th className="px-3 py-2.5">Priority</th>
                <th className="px-3 py-2.5">Finding</th>
                <th className="px-3 py-2.5">Repository</th>
                <th className="px-3 py-2.5">Category</th>
                <th className="px-3 py-2.5">Status</th>
                <th className="px-3 py-2.5">Location</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
              {items.map((f) => (
                <tr key={f.id} className="hover:bg-slate-50 dark:hover:bg-slate-900/40">
                  {canWrite && (
                    <td className="px-3 py-2">
                      <input
                        type="checkbox"
                        aria-label={`Select ${f.title}`}
                        checked={selected.includes(f.id)}
                        onChange={() => toggleOne(f.id)}
                      />
                    </td>
                  )}
                  <td className="px-3 py-2">
                    <SeverityBadge severity={f.severity} />
                  </td>
                  <td className="px-3 py-2">
                    <PriorityBadge score={f.priority_score} />
                  </td>
                  <td className="px-3 py-2">
                    <Link
                      to={`/findings/${f.id}`}
                      className="font-medium text-indigo-600 hover:underline dark:text-indigo-400"
                    >
                      {f.title}
                    </Link>
                    <div className="text-[11px] text-slate-500">
                      {f.scanner} &middot; {f.rule_id}
                    </div>
                  </td>
                  <td className="px-3 py-2">
                    <Link
                      to={`/repositories/${f.repository_id}`}
                      className="text-slate-600 hover:underline dark:text-slate-300"
                    >
                      {f.repository_name}
                    </Link>
                  </td>
                  <td className="px-3 py-2">
                    <CategoryBadge category={f.category} />
                  </td>
                  <td className="px-3 py-2">
                    <StatusBadge status={f.status} />
                  </td>
                  <td className="px-3 py-2 font-mono text-[11px] text-slate-500">
                    {f.path || "—"}
                    {f.start_line ? `:${f.start_line}` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}
