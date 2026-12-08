import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bot,
  ExternalLink,
  History,
  MessageSquare,
  ShieldOff,
  Sparkles,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { AIResponse, FindingDetail, FindingStatus, User } from "../types/api";
import {
  Button,
  Card,
  CategoryBadge,
  ErrorBanner,
  LoadingBlock,
  PriorityBadge,
  SeverityBadge,
  StatusBadge,
} from "../components/ui";
import { formatDate } from "../lib/utils";

export function FindingDetailPage() {
  const { id = "" } = useParams();
  const { activeWorkspace, canWrite } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();

  const [statusVal, setStatusVal] = useState<FindingStatus | "">("");
  const [assigneeId, setAssigneeId] = useState<string>("");
  const [note, setNote] = useState("");
  const [commentBody, setCommentBody] = useState("");
  const [suppressReason, setSuppressReason] = useState("");
  const [suppressDays, setSuppressDays] = useState("30");
  const [aiResult, setAiResult] = useState<AIResponse | null>(null);
  const [aiError, setAiError] = useState("");

  const detailQuery = useQuery<FindingDetail>({
    queryKey: ["finding", id],
    queryFn: () => apiFetch(`/findings/${id}`),
    enabled: Boolean(id),
  });

  const assigneesQuery = useQuery<{ items: (User & { role: string })[] }>({
    queryKey: ["assignees", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/assignees`),
    enabled: Boolean(wsId),
  });

  const updateMutation = useMutation({
    mutationFn: () =>
      apiFetch<FindingDetail>(`/findings/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          status: statusVal || undefined,
          assignee_id: assigneeId === "__unchanged__" ? undefined : assigneeId || "",
          note: note.trim() || undefined,
        }),
      }),
    onSuccess: () => {
      setNote("");
      setStatusVal("");
      queryClient.invalidateQueries({ queryKey: ["finding", id] });
      queryClient.invalidateQueries({ queryKey: ["findings"] });
    },
  });

  const commentMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/findings/${id}/comments`, {
        method: "POST",
        body: JSON.stringify({ body: commentBody }),
      }),
    onSuccess: () => {
      setCommentBody("");
      queryClient.invalidateQueries({ queryKey: ["finding", id] });
    },
  });

  const suppressMutation = useMutation({
    mutationFn: () => {
      const days = Number(suppressDays) || 30;
      const expiresAt = new Date(Date.now() + days * 86400 * 1000).toISOString();
      return apiFetch(`/findings/${id}/suppressions`, {
        method: "POST",
        body: JSON.stringify({ reason: suppressReason, expires_at: expiresAt }),
      });
    },
    onSuccess: () => {
      setSuppressReason("");
      queryClient.invalidateQueries({ queryKey: ["finding", id] });
    },
  });

  const revokeSuppressMutation = useMutation({
    mutationFn: (suppId: string) =>
      apiFetch(`/findings/${id}/suppressions/${suppId}`, { method: "DELETE" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["finding", id] }),
  });

  const explainMutation = useMutation({
    mutationFn: () =>
      apiFetch<AIResponse>(`/workspaces/${wsId}/ai/explain-finding`, {
        method: "POST",
        body: JSON.stringify({ finding_id: id }),
      }),
    onSuccess: (res) => {
      setAiError("");
      setAiResult(res);
    },
    onError: (err: unknown) =>
      setAiError(err instanceof Error ? err.message : "AI request failed"),
  });

  const proposeFixMutation = useMutation({
    mutationFn: () =>
      apiFetch<AIResponse>(`/workspaces/${wsId}/ai/propose-fix`, {
        method: "POST",
        body: JSON.stringify({ finding_id: id }),
      }),
    onSuccess: (res) => {
      setAiError("");
      setAiResult(res);
    },
    onError: (err: unknown) =>
      setAiError(err instanceof Error ? err.message : "AI fix proposal failed"),
  });

  if (detailQuery.isLoading) return <LoadingBlock label="Loading finding details..." />;
  if (detailQuery.error) {
    return <ErrorBanner error={detailQuery.error} onRetry={() => detailQuery.refetch()} />;
  }

  const f = detailQuery.data!;
  const ev = f.evidence || {};

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="mb-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <Link
              to={`/repositories/${f.repository_id}`}
              className="text-indigo-600 hover:underline dark:text-indigo-400"
            >
              {f.repository_name}
            </Link>
            <span>/</span>
            <span className="font-mono">{f.rule_id}</span>
          </div>
          <h1 className="text-xl font-bold tracking-tight">{f.title}</h1>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <SeverityBadge severity={f.severity} />
            <StatusBadge status={f.status} />
            <CategoryBadge category={f.category} />
            <PriorityBadge score={f.priority_score} />
            <span className="text-xs text-slate-500">
              Scanner: <strong>{f.scanner}</strong> &middot; Confidence:{" "}
              <strong>{f.confidence}</strong> &middot; Seen {f.occurrence_count}x
            </span>
          </div>
        </div>

        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="secondary"
            disabled={explainMutation.isPending}
            onClick={() => explainMutation.mutate()}
          >
            <Bot className="h-3.5 w-3.5" />
            <span>{explainMutation.isPending ? "Explaining..." : "AI Explain"}</span>
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={proposeFixMutation.isPending}
            onClick={() => proposeFixMutation.mutate()}
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>{proposeFixMutation.isPending ? "Drafting diff..." : "Propose Fix Diff"}</span>
          </Button>
        </div>
      </div>

      {aiError && <ErrorBanner error={new Error(aiError)} />}

      {aiResult && (
        <Card className="border-indigo-500/40 bg-indigo-500/5 p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold text-indigo-600 dark:text-indigo-300">
              AI Advisory Output ({aiResult.provider} / {aiResult.model})
            </span>
            <span className="rounded bg-amber-500/15 px-2 py-0.5 text-[11px] text-amber-600 dark:text-amber-300">
              {aiResult.disclaimer}
            </span>
          </div>
          <div className="whitespace-pre-wrap text-sm leading-relaxed">{aiResult.answer}</div>
          {aiResult.diff && (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="font-semibold">Proposed Unified Diff (Never Auto-Applied)</span>
                {aiResult.diff_validation && (
                  <span
                    className={
                      aiResult.diff_validation.valid ? "text-emerald-500" : "text-amber-500"
                    }
                  >
                    {aiResult.diff_validation.reason}
                  </span>
                )}
              </div>
              <pre className="overflow-x-auto rounded bg-slate-950 p-3 font-mono text-xs text-slate-100">
                {aiResult.diff}
              </pre>
              {aiResult.rollback_guidance && (
                <p className="text-[11px] text-slate-500">
                  Rollback: {aiResult.rollback_guidance}
                </p>
              )}
            </div>
          )}
        </Card>
      )}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          <Card className="p-4 space-y-3">
            <h2 className="text-sm font-semibold">Evidence &amp; Provenance</h2>
            {f.category === "secret" && (
              <div className="rounded border border-amber-500/30 bg-amber-500/10 p-2.5 text-xs text-amber-800 dark:text-amber-200">
                Secret values are masked and never logged. Removing a secret from the latest commit
                does not revoke it — rotate the credential immediately and audit repository history.
              </div>
            )}
            <p className="text-xs leading-relaxed text-slate-700 dark:text-slate-300">
              {f.description}
            </p>
            {(ev.path || f.manifest_path) && (
              <div className="font-mono text-xs text-slate-500">
                Location: {String(ev.path || f.manifest_path)}
                {ev.start_line ? `:${ev.start_line}` : ""}
              </div>
            )}
            {ev.snippet && (
              <pre className="overflow-x-auto rounded bg-slate-950 p-3 font-mono text-xs text-slate-100">
                {String(ev.snippet)}
              </pre>
            )}
            {f.package_name && (
              <div className="rounded border border-slate-200 p-3 text-xs dark:border-slate-800 space-y-1">
                <div>
                  Package:{" "}
                  <strong className="font-mono">
                    {f.package_ecosystem}/{f.package_name}@{f.package_version}
                  </strong>
                </div>
                <div>
                  Introduction:{" "}
                  <strong>{ev.direct ? "Direct dependency" : "Transitive dependency"}</strong>
                </div>
                {Array.isArray(ev.chain) && ev.chain.length > 0 && (
                  <div className="font-mono text-[11px] text-slate-500">
                    Path: {ev.chain.join(" -> ")}
                  </div>
                )}
                {f.fixed_version && (
                  <div className="text-emerald-600 dark:text-emerald-400">
                    Fixed in version: <strong className="font-mono">{f.fixed_version}</strong>
                  </div>
                )}
              </div>
            )}
          </Card>

          <Card className="p-4 space-y-2">
            <h2 className="text-sm font-semibold">Remediation Guidance</h2>
            <p className="text-xs leading-relaxed text-slate-700 dark:text-slate-300">
              {f.remediation}
            </p>
            {f.references.length > 0 && (
              <div className="pt-2">
                <div className="mb-1 text-xs font-medium text-slate-500">External Advisories</div>
                <ul className="space-y-1 text-xs">
                  {f.references.map((ref, idx) => (
                    <li key={idx}>
                      <a
                        href={ref.url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex items-center gap-1 text-indigo-600 hover:underline dark:text-indigo-400"
                      >
                        <span>{ref.type}: {ref.url}</span>
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </Card>

          <Card className="p-4 space-y-3">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold">
              <MessageSquare className="h-4 w-4" />
              <span>Discussion ({f.comments.length})</span>
            </h2>
            <div className="space-y-2">
              {f.comments.map((c) => (
                <div
                  key={c.id}
                  className="rounded border border-slate-200 p-2.5 text-xs dark:border-slate-800"
                >
                  <div className="flex justify-between text-[11px] text-slate-500">
                    <strong className="text-slate-900 dark:text-slate-100">{c.author_label}</strong>
                    <span>{formatDate(c.created_at)}</span>
                  </div>
                  <p className="mt-1 whitespace-pre-wrap">{c.body}</p>
                </div>
              ))}
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (commentBody.trim()) commentMutation.mutate();
              }}
              className="flex gap-2"
            >
              <input
                value={commentBody}
                onChange={(e) => setCommentBody(e.target.value)}
                placeholder="Add a remediation comment..."
                className="flex-1 rounded border border-slate-300 bg-white px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-950"
              />
              <Button size="sm" type="submit" disabled={commentMutation.isPending}>
                Comment
              </Button>
            </form>
          </Card>
        </div>

        <div className="space-y-4">
          <Card className="p-4 space-y-3 text-xs">
            <h2 className="text-sm font-semibold">Triage &amp; Assignment</h2>
            {canWrite ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  updateMutation.mutate();
                }}
                className="space-y-2.5"
              >
                <div>
                  <label className="mb-1 block font-medium">Status</label>
                  <select
                    value={statusVal || f.status}
                    onChange={(e) => setStatusVal(e.target.value as FindingStatus)}
                    className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
                  >
                    <option value="open">Open</option>
                    <option value="in_review">In Review</option>
                    <option value="accepted_risk">Accepted Risk</option>
                    <option value="false_positive">False Positive</option>
                    <option value="fixed">Fixed</option>
                    <option value="reopened">Reopened</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-medium">Assignee</label>
                  <select
                    value={assigneeId || f.assignee_id || ""}
                    onChange={(e) => setAssigneeId(e.target.value)}
                    className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
                  >
                    <option value="">Unassigned</option>
                    {(assigneesQuery.data?.items || []).map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.name || u.email} ({u.role})
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="mb-1 block font-medium">Audit note</label>
                  <input
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Reason for status change..."
                    className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
                  />
                </div>
                <Button type="submit" size="sm" className="w-full" disabled={updateMutation.isPending}>
                  Save triage update
                </Button>
              </form>
            ) : (
              <p className="text-slate-500">Viewer role has read-only access to findings.</p>
            )}
          </Card>

          <Card className="p-4 space-y-2 text-xs">
            <h2 className="text-sm font-semibold">Explainable Priority Breakdown</h2>
            <p className="text-[11px] text-slate-500">
              Source severity ({f.source_severity}) is displayed separately from Repozen priority (
              {f.priority_score}/100):
            </p>
            <ul className="space-y-1">
              {f.priority_factors.map((factor, idx) => (
                <li key={idx} className="flex justify-between">
                  <span>{factor.label}</span>
                  <span className="font-mono font-semibold">
                    {factor.delta >= 0 ? `+${factor.delta}` : factor.delta}
                  </span>
                </li>
              ))}
            </ul>
          </Card>

          {canWrite && (
            <Card className="p-4 space-y-2.5 text-xs">
              <h2 className="flex items-center gap-1.5 text-sm font-semibold">
                <ShieldOff className="h-4 w-4" />
                <span>Time-Bounded Suppression</span>
              </h2>
              {f.suppressions.map((s) => (
                <div
                  key={s.id}
                  className="flex items-start justify-between gap-2 rounded border border-slate-200 p-2 dark:border-slate-800"
                >
                  <div>
                    <p className="font-medium">{s.reason}</p>
                    <p className="text-[11px] text-slate-500">Expires: {formatDate(s.expires_at)}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => revokeSuppressMutation.mutate(s.id)}
                    className="text-rose-500 hover:underline"
                  >
                    Revoke
                  </button>
                </div>
              ))}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (suppressReason.trim().length >= 5) suppressMutation.mutate();
                }}
                className="space-y-2"
              >
                <input
                  required
                  minLength={5}
                  value={suppressReason}
                  onChange={(e) => setSuppressReason(e.target.value)}
                  placeholder="Suppression justification..."
                  className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
                />
                <div className="flex gap-2">
                  <select
                    value={suppressDays}
                    onChange={(e) => setSuppressDays(e.target.value)}
                    className="rounded border border-slate-300 bg-white px-2 py-1 dark:border-slate-700 dark:bg-slate-950"
                  >
                    <option value="7">7 days</option>
                    <option value="30">30 days</option>
                    <option value="90">90 days</option>
                  </select>
                  <Button type="submit" size="sm" variant="secondary" className="flex-1">
                    Suppress
                  </Button>
                </div>
              </form>
            </Card>
          )}

          <Card className="p-4 space-y-2 text-xs">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold">
              <History className="h-4 w-4" />
              <span>State History</span>
            </h2>
            <ul className="space-y-2">
              {f.history.map((h) => (
                <li key={h.id} className="border-l-2 border-slate-300 pl-2 dark:border-slate-700">
                  <div className="font-medium">
                    {h.from_status ? `${h.from_status} -> ${h.to_status}` : h.to_status}
                  </div>
                  <div className="text-[11px] text-slate-500">
                    {h.actor_label} &middot; {formatDate(h.created_at)}
                  </div>
                  {h.reason && <div className="text-[11px]">{h.reason}</div>}
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}
