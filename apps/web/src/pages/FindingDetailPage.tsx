import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ExternalLink,
  FileCode2,
  History,
  MessageSquare,
  ShieldCheck,
  ShieldOff,
  Sparkles,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type {
  AIResponse,
  FindingDetail,
  FindingStatus,
  ReachabilityInfo,
  RemediationVerificationItem,
  User,
} from "../types/api";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CategoryBadge,
  CopyButton,
  ErrorBanner,
  FormField,
  GlassPanel,
  Input,
  LoadingBlock,
  PageHeader,
  PriorityBadge,
  ReachabilityBadge,
  Select,
  SeverityBadge,
  StatusBadge,
  Textarea,
} from "../components/ui";
import { TechMetaPill } from "../components/SecurityVisuals";
import { CodeBlock } from "../components/CodeBlock";
import { useToast } from "../components/toast-context";
import { formatDate, safeExternalUrl } from "../lib/utils";

export function FindingDetailPage() {
  const { id = "" } = useParams();
  const { activeWorkspace, canWrite, user } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();
  const toast = useToast();

  const [statusVal, setStatusVal] = useState<FindingStatus | "">("");
  const [assigneeId, setAssigneeId] = useState<string>("__unchanged__");
  const [note, setNote] = useState("");
  const [commentBody, setCommentBody] = useState("");
  const [suppressReason, setSuppressReason] = useState("");
  const [suppressDays, setSuppressDays] = useState("30");
  const [suppressOwnerId, setSuppressOwnerId] = useState("");
  const [suppressError, setSuppressError] = useState("");
  const [verifyNote, setVerifyNote] = useState("");
  const [verifyError, setVerifyError] = useState("");
  const [aiResult, setAiResult] = useState<AIResponse | null>(null);
  const [aiError, setAiError] = useState("");

  const hadPendingVerificationRef = useRef(false);

  useEffect(() => {
    setStatusVal("");
    setAssigneeId("__unchanged__");
    setNote("");
    setCommentBody("");
    setSuppressReason("");
    setSuppressError("");
    setVerifyNote("");
    setVerifyError("");
    setAiResult(null);
    setAiError("");
    hadPendingVerificationRef.current = false;
  }, [id]);

  useEffect(() => {
    if (!suppressOwnerId && user?.id) {
      setSuppressOwnerId(user.id);
    }
  }, [user?.id, suppressOwnerId]);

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

  const verificationsQuery = useQuery<{ items: RemediationVerificationItem[] }>({
    queryKey: ["finding", id, "verifications"],
    queryFn: () => apiFetch(`/findings/${id}/remediation-verifications`),
    enabled: Boolean(id),
    refetchInterval: (q) =>
      (q.state.data?.items || []).some((item) => item.status === "pending")
        ? 3000
        : false,
  });

  useEffect(() => {
    const items = verificationsQuery.data?.items || [];
    const hasPending = items.some((item) => item.status === "pending");
    if (hadPendingVerificationRef.current && !hasPending) {
      void queryClient.invalidateQueries({ queryKey: ["finding", id] });
      void queryClient.invalidateQueries({ queryKey: ["findings"] });
    }
    hadPendingVerificationRef.current = hasPending;
  }, [verificationsQuery.data, id, queryClient]);

  const updateMutation = useMutation({
    mutationFn: () =>
      apiFetch<FindingDetail>(`/findings/${id}`, {
        method: "PATCH",
        body: JSON.stringify({
          status: statusVal || undefined,
          assignee_id:
            assigneeId === "__unchanged__" ? undefined : assigneeId || "",
          note: note.trim() || undefined,
        }),
      }),
    onSuccess: () => {
      setNote("");
      setStatusVal("");
      setAssigneeId("__unchanged__");
      queryClient.invalidateQueries({ queryKey: ["finding", id] });
      queryClient.invalidateQueries({ queryKey: ["findings"] });
      toast.success("Triage update saved");
    },
    onError: (err: unknown) =>
      toast.error("Failed to save triage update", err instanceof Error ? err.message : undefined),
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
      toast.success("Comment posted");
    },
    onError: (err: unknown) =>
      toast.error("Failed to post comment", err instanceof Error ? err.message : undefined),
  });

  const suppressMutation = useMutation({
    mutationFn: () => {
      const days = Number(suppressDays) || 30;
      const expiresAt = new Date(Date.now() + days * 86400 * 1000).toISOString();
      const ownerId =
        suppressOwnerId || user?.id || assigneesQuery.data?.items?.[0]?.id || "";
      return apiFetch(`/findings/${id}/suppressions`, {
        method: "POST",
        body: JSON.stringify({
          owner_id: ownerId,
          reason: suppressReason.trim(),
          expires_at: expiresAt,
        }),
      });
    },
    onSuccess: () => {
      setSuppressReason("");
      setSuppressError("");
      queryClient.invalidateQueries({ queryKey: ["finding", id] });
      toast.success("Finding suppressed");
    },
    onError: (err: unknown) =>
      setSuppressError(err instanceof Error ? err.message : "Could not create suppression"),
  });

  const revokeSuppressMutation = useMutation({
    mutationFn: (suppId: string) =>
      apiFetch(`/findings/${id}/suppressions/${suppId}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["finding", id] });
      toast.info("Suppression revoked");
    },
    onError: (err: unknown) =>
      toast.error("Failed to revoke suppression", err instanceof Error ? err.message : undefined),
  });

  const verifyMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/findings/${id}/remediation-verifications`, {
        method: "POST",
        body: JSON.stringify({ note: verifyNote.trim() || undefined }),
      }),
    onSuccess: () => {
      setVerifyNote("");
      setVerifyError("");
      queryClient.invalidateQueries({ queryKey: ["finding", id, "verifications"] });
      toast.success("Verification scan queued");
    },
    onError: (err: unknown) =>
      setVerifyError(err instanceof Error ? err.message : "Could not queue verification"),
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
    return <ErrorBanner error={detailQuery.error} onRetry={() => void detailQuery.refetch()} />;
  }

  const f = detailQuery.data!;
  const ev = f.evidence || {};
  const locationPath = String(ev.path || f.manifest_path || f.path || "");
  const reachability = ev.reachability as ReachabilityInfo | undefined;
  const assignees = assigneesQuery.data?.items || [];
  const verifications = verificationsQuery.data?.items || [];

  return (
    <div className="space-y-5">
      {/* Liquid Glass Investigation Header */}
      <GlassPanel variant="primary" rim>
        <div className="relative z-10 p-5 sm:p-6">
          <PageHeader
            breadcrumbs={[
              { label: "Findings", to: "/findings" },
              { label: f.repository_name, to: `/repositories/${f.repository_id}` },
              { label: f.rule_id },
            ]}
            title={f.title}
            description={
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <SeverityBadge severity={f.severity} />
                <StatusBadge status={f.status} />
                <CategoryBadge category={f.category} />
                <PriorityBadge score={f.priority_score} />
                <span className="inline-flex items-center gap-1">
                  <TechMetaPill tone="accent">{f.rule_id}</TechMetaPill>
                  <CopyButton
                    text={f.rule_id}
                    label="Copy rule ID"
                    size="icon"
                    className="h-6 w-6"
                  />
                </span>
                <span className="text-[11px] text-[var(--text-muted)]">
                  Scanner: <strong className="text-[var(--text-secondary)]">{f.scanner}</strong>
                  {" · "}Confidence:{" "}
                  <strong className="text-[var(--text-secondary)]">{f.confidence}</strong>
                  {" · "}Seen{" "}
                  <strong className="tabular-nums text-[var(--text-secondary)]">
                    {f.occurrence_count}×
                  </strong>
                </span>
              </div>
            }
            actions={
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="secondary"
                  loading={explainMutation.isPending}
                  onClick={() => explainMutation.mutate()}
                >
                  {!explainMutation.isPending && <Bot className="h-3.5 w-3.5" aria-hidden="true" />}
                  <span>{explainMutation.isPending ? "Explaining..." : "AI Explain"}</span>
                </Button>
                <Button
                  size="sm"
                  variant="subtle"
                  loading={proposeFixMutation.isPending}
                  onClick={() => proposeFixMutation.mutate()}
                >
                  {!proposeFixMutation.isPending && (
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  )}
                  <span>{proposeFixMutation.isPending ? "Drafting diff..." : "Propose Fix Diff"}</span>
                </Button>
              </div>
            }
          />
        </div>
      </GlassPanel>

      {aiError && <ErrorBanner error={new Error(aiError)} />}

      {/* Distinct AI Advisory Output panel (glass violet-indigo accent) */}
      {aiResult && (
        <GlassPanel variant="elevated" rim className="border-[var(--accent-border)]">
          <div className="space-y-3.5 p-5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <Bot className="h-4 w-4 text-[var(--accent-text)]" aria-hidden="true" />
              <span className="text-[13px] font-semibold text-[var(--text-primary)]">
                AI Advisory Output
              </span>
              <Badge tone="accent">
                {aiResult.provider} / {aiResult.model}
              </Badge>
              <Badge tone={aiResult.external ? "warning" : "success"}>
                {aiResult.external ? "External AI" : "Local AI"}
              </Badge>
            </div>
            <Badge tone="warning">{aiResult.disclaimer}</Badge>
          </div>

          <div className="whitespace-pre-wrap text-[13px] leading-relaxed text-[var(--text-primary)]">
            {aiResult.answer}
          </div>

          {aiResult.diff && (
            <div className="space-y-2 pt-1">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold text-[var(--text-primary)]">
                  Proposed Unified Diff (Advisory — Never Auto-Applied)
                </span>
                {aiResult.diff_validation && (
                  <Badge tone={aiResult.diff_validation.valid ? "success" : "warning"}>
                    {aiResult.diff_validation.valid ? (
                      <CheckCircle2 className="h-3 w-3" />
                    ) : (
                      <AlertTriangle className="h-3 w-3" />
                    )}
                    {aiResult.diff_validation.reason}
                  </Badge>
                )}
              </div>
              <CodeBlock
                code={aiResult.diff}
                language="diff"
                filename="proposed-fix.patch"
                isDiff
                maxHeight="360px"
              />
              {aiResult.rollback_guidance && (
                <p className="text-[11px] text-[var(--text-muted)]">
                  <strong className="text-[var(--text-secondary)]">Rollback guidance:</strong>{" "}
                  {aiResult.rollback_guidance}
                </p>
              )}
            </div>
          )}
          </div>
        </GlassPanel>
      )}

      {/* Investigation two-column layout */}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Main evidence & remediation column */}
        <div className="space-y-4 lg:col-span-8">
          <Card className="space-y-4 border-l-2 border-l-[var(--cyan)] p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                Verified Scanner Evidence &amp; Provenance
              </h2>
              <Badge tone="cyan">Scanner evidence</Badge>
            </div>

            {f.category === "secret" && (
              <AlertBanner tone="warning" title="Secret value masked">
                Secret values are masked and never logged. Removing a secret from the latest commit
                does not revoke it — rotate the credential immediately and audit repository history.
              </AlertBanner>
            )}

            <p className="text-[13px] leading-relaxed text-[var(--text-secondary)]">
              {f.description}
            </p>

            {locationPath && (
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] px-3 py-2 text-xs">
                <div className="flex min-w-0 items-center gap-2 font-mono text-[var(--text-secondary)]">
                  <FileCode2 className="h-3.5 w-3.5 shrink-0 text-[var(--text-faint)]" />
                  <span className="truncate">
                    {locationPath}
                    {ev.start_line ? `:${ev.start_line}` : ""}
                  </span>
                </div>
                {ev.path && (
                  <Link
                    to={`/repositories/${f.repository_id}?tab=explorer&path=${encodeURIComponent(String(ev.path))}${ev.start_line ? `&line=${ev.start_line}` : ""}`}
                    className="shrink-0 text-[11px] font-medium text-[var(--accent-text)] hover:underline"
                  >
                    Open in explorer →
                  </Link>
                )}
              </div>
            )}

            {ev.snippet && (
              <CodeBlock
                code={String(ev.snippet)}
                filename={locationPath || undefined}
                startLine={typeof ev.start_line === "number" ? ev.start_line : 1}
                highlightLine={typeof ev.start_line === "number" ? ev.start_line : null}
                maxHeight="340px"
              />
            )}

            {f.package_name && (
              <div className="space-y-2 rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] p-3.5 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <span className="text-[var(--text-muted)]">Package: </span>
                    <strong className="font-mono text-[var(--text-primary)]">
                      {f.package_ecosystem}/{f.package_name}@{f.package_version}
                    </strong>
                  </div>
                  <Badge tone={ev.direct ? "cyan" : "neutral"}>
                    {ev.direct ? "Direct dependency" : "Transitive dependency"}
                  </Badge>
                </div>

                {Array.isArray(ev.chain) && ev.chain.length > 0 && (
                  <div className="font-mono text-[11px] text-[var(--text-muted)]">
                    Introduction path: {ev.chain.join(" → ")}
                  </div>
                )}

                <div className="flex flex-wrap items-center gap-3 pt-1">
                  <div className="flex items-center gap-1.5">
                    <span className="text-[var(--text-muted)]">Reachability:</span>
                    <ReachabilityBadge status={reachability?.status} />
                  </div>
                  {f.fixed_version && (
                    <Badge tone="success">
                      Fixed in <span className="font-mono">{f.fixed_version}</span>
                    </Badge>
                  )}
                </div>

                {reachability?.rationale && (
                  <p className="text-[11px] leading-relaxed text-[var(--text-muted)]">
                    {reachability.rationale}
                  </p>
                )}
              </div>
            )}
          </Card>

          <Card className="space-y-3 p-5">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">
              Remediation Guidance
            </h2>
            <p className="text-[13px] leading-relaxed text-[var(--text-secondary)]">
              {f.remediation}
            </p>
            {f.references.length > 0 && (
              <div className="border-t border-[var(--border-subtle)] pt-3">
                <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                  External Advisories
                </div>
                <ul className="space-y-1.5 text-xs">
                  {f.references.map((ref, idx) => {
                    const href = safeExternalUrl(ref.url);
                    return (
                      <li key={idx}>
                        {href ? (
                          <a
                            href={href}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1.5 break-all text-[var(--accent-text)] hover:underline"
                          >
                            <Badge tone="neutral">{ref.type}</Badge>
                            <span>{ref.url}</span>
                            <ExternalLink className="h-3 w-3 shrink-0" aria-hidden="true" />
                          </a>
                        ) : (
                          <span className="text-[var(--text-muted)]">
                            {ref.type}: {ref.url}
                          </span>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}
          </Card>

          {/* Remediation Verification */}
          <Card className="space-y-3 p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
                <ShieldCheck className="h-4 w-4 text-[var(--success-text)]" aria-hidden="true" />
                <span>Remediation Verification</span>
              </h2>
              <span className="text-[11px] text-[var(--text-muted)]">
                Re-runs matching scanner to confirm resolution
              </span>
            </div>

            {verifyError && <AlertBanner tone="danger">{verifyError}</AlertBanner>}

            {canWrite && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  verifyMutation.mutate();
                }}
                className="flex flex-wrap gap-2"
              >
                <Input
                  value={verifyNote}
                  onChange={(e) => setVerifyNote(e.target.value)}
                  placeholder="Optional note (e.g. upgraded dependency in commit abc123)..."
                  className="h-8 min-w-[200px] flex-1 text-xs"
                />
                <Button
                  type="submit"
                  size="sm"
                  variant="secondary"
                  loading={verifyMutation.isPending}
                >
                  Verify fix
                </Button>
              </form>
            )}

            {verifications.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">
                No remediation verification scans recorded yet. Failed or degraded reruns are
                marked <em>inconclusive</em> — findings are only marked fixed after a clean
                matching scan.
              </p>
            ) : (
              <ul className="divide-y divide-[var(--border-subtle)] text-xs">
                {verifications.map((item) => (
                  <li key={item.id} className="flex flex-wrap items-start justify-between gap-2 py-2.5">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <StatusBadge status={item.status} />
                        <span className="text-[11px] text-[var(--text-faint)]">
                          {formatDate(item.completed_at || item.created_at)}
                        </span>
                      </div>
                      {item.note && (
                        <p className="mt-1 text-[11px] text-[var(--text-secondary)]">{item.note}</p>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>

          {/* Discussion */}
          <Card className="space-y-3 p-5">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
              <MessageSquare className="h-4 w-4 text-[var(--text-muted)]" aria-hidden="true" />
              <span>Discussion ({f.comments.length})</span>
            </h2>
            {f.comments.length === 0 ? (
              <p className="text-xs text-[var(--text-muted)]">No remediation notes yet.</p>
            ) : (
              <div className="space-y-2.5">
                {f.comments.map((c) => (
                  <div
                    key={c.id}
                    className="rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--text-faint)]">
                      <strong className="font-semibold text-[var(--text-primary)]">
                        {c.author_label}
                      </strong>
                      <span>{formatDate(c.created_at)}</span>
                    </div>
                    <p className="mt-1.5 whitespace-pre-wrap leading-relaxed text-[var(--text-secondary)]">
                      {c.body}
                    </p>
                  </div>
                ))}
              </div>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (commentBody.trim()) commentMutation.mutate();
              }}
              className="space-y-2 pt-1"
            >
              <Textarea
                rows={2}
                value={commentBody}
                onChange={(e) => setCommentBody(e.target.value)}
                placeholder="Add a remediation comment..."
                className="text-xs"
              />
              <div className="flex justify-end">
                <Button
                  size="sm"
                  type="submit"
                  loading={commentMutation.isPending}
                  disabled={!commentBody.trim()}
                >
                  Comment
                </Button>
              </div>
            </form>
          </Card>
        </div>

        {/* Right sticky metadata & triage rail */}
        <div className="space-y-4 lg:sticky lg:top-[82px] lg:col-span-4 lg:self-start">
          <Card variant="subtle" className="space-y-3 p-4.5 text-xs">
            <h2 className="text-sm font-semibold text-[var(--text-primary)]">
              Triage &amp; Assignment
            </h2>
            {canWrite ? (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  updateMutation.mutate();
                }}
                className="space-y-3"
              >
                <FormField label="Status" htmlFor="finding-status-select">
                  <Select
                    id="finding-status-select"
                    value={statusVal || f.status}
                    onChange={(e) => setStatusVal(e.target.value as FindingStatus)}
                    className="h-8 text-xs"
                  >
                    <option value="open">Open</option>
                    <option value="in_review">In Review</option>
                    <option value="accepted_risk">Accepted Risk</option>
                    <option value="false_positive">False Positive</option>
                    <option value="fixed">Fixed</option>
                    <option value="reopened">Reopened</option>
                  </Select>
                </FormField>
                <FormField label="Assignee" htmlFor="finding-assignee-select">
                  <Select
                    id="finding-assignee-select"
                    value={
                      assigneeId === "__unchanged__" ? f.assignee_id || "" : assigneeId
                    }
                    onChange={(e) => setAssigneeId(e.target.value)}
                    className="h-8 text-xs"
                  >
                    <option value="">Unassigned</option>
                    {assignees.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.name || u.email} ({u.role})
                      </option>
                    ))}
                  </Select>
                </FormField>
                <FormField label="Audit note" htmlFor="finding-audit-note">
                  <Input
                    id="finding-audit-note"
                    value={note}
                    onChange={(e) => setNote(e.target.value)}
                    placeholder="Reason for status change..."
                    className="h-8 text-xs"
                  />
                </FormField>
                <Button
                  type="submit"
                  size="sm"
                  className="w-full"
                  loading={updateMutation.isPending}
                >
                  Save triage update
                </Button>
              </form>
            ) : (
              <p className="text-[var(--text-muted)]">
                Viewer role has read-only access to findings.
              </p>
            )}
          </Card>

          <Card className="space-y-3 p-4 text-xs">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                Explainable Priority Breakdown
              </h2>
              <PriorityBadge score={f.priority_score} />
            </div>
            <p className="text-[11px] leading-relaxed text-[var(--text-muted)]">
              Source severity (<strong className="text-[var(--text-secondary)]">{f.source_severity}</strong>)
              is kept separate from Repozen priority (
              <span className="tabular-nums font-mono">{f.priority_score}</span>/100):
            </p>
            <ul className="space-y-2">
              {f.priority_factors.map((factor, idx) => (
                <li key={idx} className="space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-secondary)]">{factor.label}</span>
                    <span
                      className={`tabular-nums font-mono font-semibold ${
                        factor.delta >= 0
                          ? "text-[var(--sev-high-text)]"
                          : "text-[var(--success-text)]"
                      }`}
                    >
                      {factor.delta >= 0 ? `+${factor.delta}` : factor.delta}
                    </span>
                  </div>
                  <div className="h-1 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                    <div
                      className={`h-full rounded-full ${
                        factor.delta >= 0 ? "bg-[var(--accent)]" : "bg-[var(--success)]"
                      }`}
                      style={{
                        width: `${Math.min(100, Math.max(4, Math.abs(factor.delta)))}%`,
                      }}
                    />
                  </div>
                </li>
              ))}
            </ul>
          </Card>

          {canWrite && (
            <Card className="space-y-3 p-4 text-xs">
              <h2 className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
                <ShieldOff className="h-4 w-4 text-[var(--text-muted)]" aria-hidden="true" />
                <span>Time-Bounded Suppression</span>
              </h2>
              {suppressError && <AlertBanner tone="danger">{suppressError}</AlertBanner>}
              {f.suppressions.map((s) => (
                <div
                  key={s.id}
                  className="flex items-start justify-between gap-2 rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] p-2.5"
                >
                  <div className="min-w-0">
                    <p className="font-medium text-[var(--text-primary)]">{s.reason}</p>
                    <p className="mt-0.5 text-[11px] text-[var(--text-faint)]">
                      Expires: {formatDate(s.expires_at)}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => revokeSuppressMutation.mutate(s.id)}
                    className="shrink-0 cursor-pointer text-[11px] font-medium text-[var(--danger-text)] hover:underline"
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
                className="space-y-2.5"
              >
                <FormField label="Accountable owner" htmlFor="suppression-owner">
                  <Select
                    id="suppression-owner"
                    value={suppressOwnerId}
                    onChange={(e) => setSuppressOwnerId(e.target.value)}
                    className="h-8 text-xs"
                  >
                    {assignees.map((u) => (
                      <option key={u.id} value={u.id}>
                        {u.name || u.email} ({u.role})
                      </option>
                    ))}
                  </Select>
                </FormField>
                <Input
                  required
                  minLength={5}
                  value={suppressReason}
                  onChange={(e) => setSuppressReason(e.target.value)}
                  placeholder="Suppression justification (min 5 chars)..."
                  aria-label="Suppression justification"
                  className="h-8 text-xs"
                />
                <div className="flex gap-2">
                  <Select
                    value={suppressDays}
                    onChange={(e) => setSuppressDays(e.target.value)}
                    aria-label="Suppression duration"
                    fullWidth={false}
                    compact
                    className="w-28 shrink-0"
                  >
                    <option value="7">7 days</option>
                    <option value="30">30 days</option>
                    <option value="90">90 days</option>
                  </Select>
                  <Button
                    type="submit"
                    size="sm"
                    variant="secondary"
                    loading={suppressMutation.isPending}
                    className="flex-1"
                  >
                    Suppress
                  </Button>
                </div>
              </form>
            </Card>
          )}

          <Card className="space-y-3 p-4 text-xs">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
              <History className="h-4 w-4 text-[var(--text-muted)]" aria-hidden="true" />
              <span>Audit &amp; State History</span>
            </h2>
            {f.history.length === 0 ? (
              <p className="text-[var(--text-muted)]">No state transitions recorded yet.</p>
            ) : (
              <ol className="space-y-3 border-l border-[var(--border-default)] pl-3">
                {f.history.map((h) => (
                  <li key={h.id} className="relative">
                    <span
                      aria-hidden="true"
                      className="absolute -left-[16.5px] top-1.5 h-2 w-2 rounded-full border border-[var(--border-strong)] bg-[var(--accent)]"
                    />
                    <div className="font-medium text-[var(--text-primary)]">
                      {h.from_status
                        ? `${h.from_status.replace(/_/g, " ")} → ${h.to_status.replace(/_/g, " ")}`
                        : h.to_status.replace(/_/g, " ")}
                    </div>
                    <div className="text-[11px] text-[var(--text-faint)]">
                      {h.actor_label} &middot; {formatDate(h.created_at)}
                    </div>
                    {h.reason && (
                      <div className="mt-0.5 text-[11px] text-[var(--text-secondary)]">
                        {h.reason}
                      </div>
                    )}
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </div>
      </div>
    </div>
  );
}
