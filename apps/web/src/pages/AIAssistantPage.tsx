import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowUpRight,
  Bot,
  Eye,
  FileCode2,
  GitCommit,
  Lock,
  Send,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { AIConfig, AIResponse, Repository, Scan } from "../types/api";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  CopyButton,
  EmptyState,
  ErrorBanner,
  GlassPanel,
  LoadingBlock,
  PageHeader,
  Select,
  Textarea,
} from "../components/ui";
import { TechMetaPill } from "../components/SecurityVisuals";
import { CodeBlock } from "../components/CodeBlock";
import { shortSha } from "../lib/utils";

const SUGGESTED_PROMPTS = [
  "Where is authentication handled and how are sessions validated?",
  "Trace how external input reaches database queries or shell execution.",
  "Summarize the entry points and primary module architecture.",
  "Which files handle secrets, API keys, or environment configuration?",
];

export function AIAssistantPage() {
  const { activeWorkspace } = useAuth();
  const wsId = activeWorkspace?.id || "";

  const [repoId, setRepoId] = useState("");
  const [question, setQuestion] = useState("");
  const [previewOnly, setPreviewOnly] = useState(false);
  const [response, setResponse] = useState<AIResponse | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setRepoId("");
    setResponse(null);
    setError("");
  }, [wsId]);

  const configQuery = useQuery<AIConfig>({
    queryKey: ["ai", "config", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/ai/config`),
    enabled: Boolean(wsId),
  });

  const reposQuery = useQuery<{ items: Repository[] }>({
    queryKey: ["repositories", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/repositories`),
    enabled: Boolean(wsId),
  });

  const scansQuery = useQuery<{ items: Scan[] }>({
    queryKey: ["repository", repoId, "scans"],
    queryFn: () => apiFetch(`/repositories/${repoId}/scans`),
    enabled: Boolean(repoId),
  });

  const askMutation = useMutation({
    mutationFn: (overridePreview?: boolean) =>
      apiFetch<AIResponse>(`/workspaces/${wsId}/ai/answer`, {
        method: "POST",
        body: JSON.stringify({
          repository_id: repoId,
          question,
          preview_only: overridePreview ?? previewOnly,
        }),
      }),
    onSuccess: (res) => {
      setError("");
      setResponse(res);
    },
    onError: (err: unknown) => setError(err instanceof Error ? err.message : "AI query failed"),
  });

  const summariseMutation = useMutation({
    mutationFn: (scanId: string) =>
      apiFetch<AIResponse>(`/workspaces/${wsId}/ai/summarise-scan`, {
        method: "POST",
        body: JSON.stringify({ scan_id: scanId, preview_only: previewOnly }),
      }),
    onSuccess: (res) => {
      setError("");
      setResponse(res);
    },
    onError: (err: unknown) => setError(err instanceof Error ? err.message : "Scan summary failed"),
  });

  if (configQuery.isLoading || reposQuery.isLoading) {
    return <LoadingBlock label="Loading AI provider configuration..." />;
  }

  const cfg = configQuery.data;
  const repos = (reposQuery.data?.items || []).filter((r) => r.status === "ready");
  const selectedRepo = repos.find((r) => r.id === repoId) || null;
  const latestScan = (scansQuery.data?.items || [])[0];
  const isBusy = askMutation.isPending || summariseMutation.isPending;

  return (
    <div className="space-y-5">
      {/* Liquid Glass Intelligence Console Header */}
      <GlassPanel variant="primary" rim>
        <div className="relative z-10 p-5 sm:p-6">
          <PageHeader
            eyebrow="Grounded Intelligence Console"
            title="AI Code & Security Assistant"
            description="Single-turn grounded Q&A with commit-pinned source citations, redacted outbound payload inspection, and scan summaries."
            badge={
              cfg?.available ? (
                <Badge tone={cfg.external ? "warning" : "success"}>
                  {cfg.external ? "External AI (Opt-in)" : "Local Provider"}
                </Badge>
              ) : (
                <Badge tone="neutral">Disabled</Badge>
              )
            }
            actions={
              <Link to="/settings?tab=ai">
                <Button size="sm" variant="secondary">
                  Configure in Settings
                </Button>
              </Link>
            }
          />

          {/* Integrated Privacy & Provider Telemetry Strip */}
          <div
            className={`mt-4 flex flex-wrap items-center justify-between gap-2 rounded-[12px] border px-4 py-3 text-xs ${
              cfg?.available
                ? cfg.external
                  ? "border-[var(--warning-border)] bg-[var(--warning-subtle)]"
                  : "border-[var(--success-border)] bg-[var(--success-subtle)]"
                : "border-[var(--border-default)] bg-[var(--bg-inset)]/70"
            }`}
          >
            <div className="flex items-start gap-2.5">
              <Lock
                className={`mt-0.5 h-4 w-4 shrink-0 ${
                  cfg?.available
                    ? cfg.external
                      ? "text-[var(--warning-text)]"
                      : "text-[var(--success-text)]"
                    : "text-[var(--text-muted)]"
                }`}
                aria-hidden="true"
              />
              <div>
                <strong className="font-semibold text-[var(--text-primary)]">
                  Provider: {cfg?.provider || "disabled"}
                  {cfg?.model ? ` (${cfg.model})` : ""}
                </strong>
                <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--text-secondary)]">
                  {cfg?.available
                    ? cfg.external
                      ? "External AI enabled via explicit workspace opt-in. Secrets and credentials are redacted prior to transmission."
                      : "Local provider active. Code excerpts stay within the local or configured Ollama endpoint."
                    : cfg?.reason ||
                      "AI is disabled. Configure a provider in Settings -> AI & Privacy."}
                </p>
              </div>
            </div>
            {cfg?.available && (
              <Badge tone={cfg.external ? "warning" : "cyan"}>
                <ShieldCheck className="h-3 w-3" aria-hidden="true" />
                Redaction active
              </Badge>
            )}
          </div>
        </div>
      </GlassPanel>

      {repos.length === 0 ? (
        <EmptyState
          icon={<Bot className="h-5 w-5" />}
          title="No indexed repositories available"
          description="Upload or connect and index a repository before asking grounded code and security questions."
          action={
            <Link to="/repositories">
              <Button size="sm">Go to Repositories</Button>
            </Link>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Left Context & Controls Rail */}
          <div className="space-y-4 lg:col-span-4">
            <Card variant="subtle" className="space-y-4 p-4.5">
              <div>
                <label
                  htmlFor="ai-target-repo"
                  className="mb-1.5 block text-xs font-medium text-[var(--text-secondary)]"
                >
                  Target repository
                </label>
                <Select
                  id="ai-target-repo"
                  required
                  value={repoId}
                  onChange={(e) => setRepoId(e.target.value)}
                  className="h-9 text-xs"
                >
                  <option value="">Select an indexed repository...</option>
                  {repos.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.full_name}
                    </option>
                  ))}
                </Select>
              </div>

              {selectedRepo && (
                <div className="space-y-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] p-3 text-[11px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-muted)]">Indexed commit</span>
                    <span className="inline-flex items-center gap-1 font-mono text-[var(--cyan-text)]">
                      <GitCommit className="h-3 w-3" aria-hidden="true" />
                      {shortSha(selectedRepo.last_indexed_commit, 10)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-muted)]">Branch</span>
                    <span className="font-mono text-[var(--text-primary)]">
                      {selectedRepo.default_branch}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-muted)]">Active findings</span>
                    <span className="tabular-nums font-semibold text-[var(--text-primary)]">
                      {selectedRepo.open_findings ?? 0}
                    </span>
                  </div>
                </div>
              )}

              <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] p-3 text-xs transition-colors hover:border-[var(--border-strong)]">
                <input
                  type="checkbox"
                  checked={previewOnly}
                  onChange={(e) => setPreviewOnly(e.target.checked)}
                  className="mt-0.5 accent-[var(--accent)]"
                />
                <span>
                  <span className="flex items-center gap-1.5 font-medium text-[var(--text-primary)]">
                    <Eye className="h-3.5 w-3.5 text-[var(--accent-text)]" aria-hidden="true" />
                    Preview outbound payload only
                  </span>
                  <span className="mt-0.5 block text-[11px] leading-relaxed text-[var(--text-muted)]">
                    Inspect redacted excerpts locally without calling the model endpoint.
                  </span>
                </span>
              </label>

              {latestScan && (
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  className="w-full"
                  loading={summariseMutation.isPending}
                  disabled={!cfg?.available || isBusy}
                  onClick={() => summariseMutation.mutate(latestScan.id)}
                >
                  <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Summarize Latest Scan</span>
                </Button>
              )}
            </Card>

            <Card variant="subtle" className="p-4.5">
              <h2 className="rz-eyebrow mb-3">
                Suggested Questions
              </h2>
              <div className="space-y-2">
                {SUGGESTED_PROMPTS.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    onClick={() => setQuestion(prompt)}
                    className="group flex w-full cursor-pointer items-start justify-between gap-2 rounded-[10px] border border-[var(--border-default)] bg-[var(--bg-inset)]/70 px-3 py-2.5 text-left text-xs leading-snug text-[var(--text-secondary)] transition-all hover:border-[var(--accent-border)] hover:bg-[var(--accent-subtle)] hover:text-[var(--text-primary)]"
                  >
                    <span>{prompt}</span>
                    <ArrowUpRight className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--text-faint)] transition-transform group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-[var(--accent-text)]" aria-hidden="true" />
                  </button>
                ))}
              </div>
              <p className="mt-3 text-[10.5px] leading-relaxed text-[var(--text-faint)]">
                Single-turn grounded queries only. Repozen does not persist chat transcripts or
                auto-apply edits.
              </p>
            </Card>
          </div>

          {/* Right Prompt Composer & Grounded Response Canvas */}
          <div className="min-w-0 space-y-4 lg:col-span-8">
            <GlassPanel variant="primary" rim>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  if (repoId && question.trim().length >= 3) askMutation.mutate(undefined);
                }}
                className="relative z-10 space-y-3 p-5"
              >
                <div className="flex items-center justify-between gap-2">
                  <label
                    htmlFor="ai-question-input"
                    className="flex items-center gap-1.5 text-xs font-semibold text-[var(--text-primary)]"
                  >
                    <Sparkles className="h-3.5 w-3.5 text-[var(--accent-text)]" aria-hidden="true" />
                    <span>Question</span>
                  </label>
                  <kbd className="hidden rounded border border-[var(--border-default)] bg-[var(--bg-inset)] px-1.5 py-0.5 font-mono text-[10px] text-[var(--text-faint)] sm:inline-block">
                    Ctrl/⌘ + Enter
                  </kbd>
                </div>
                <Textarea
                  id="ai-question-input"
                  rows={3}
                  required
                  minLength={3}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Where is authentication handled, or how does input reach eval()?"
                  onKeyDown={(e) => {
                    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                      if (cfg?.available && repoId && question.trim().length >= 3) {
                        e.preventDefault();
                        askMutation.mutate(undefined);
                      }
                    }
                  }}
                />
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] text-[var(--text-faint)]">
                    Answers include retrieved excerpts pinned to the indexed commit.
                  </span>
                  <Button
                    type="submit"
                    loading={askMutation.isPending}
                    disabled={!cfg?.available || !repoId || isBusy}
                  >
                    {!askMutation.isPending && (
                      previewOnly ? (
                        <Eye className="h-4 w-4" aria-hidden="true" />
                      ) : (
                        <Send className="h-4 w-4" aria-hidden="true" />
                      )
                    )}
                    <span>{previewOnly ? "Preview" : "Ask"}</span>
                  </Button>
                </div>
              </form>
            </GlassPanel>

            {error && <ErrorBanner error={new Error(error)} />}

            {!response && !isBusy && (
              <EmptyState
                compact
                icon={<Bot className="h-5 w-5" />}
                title="Ready for grounded analysis"
                description="Select an indexed repository, enter a question (or pick a prompt on the left), and choose Preview to inspect the redacted payload before sending."
              />
            )}

            {isBusy && (
              <LoadingBlock
                label={
                  previewOnly
                    ? "Building redacted outbound payload preview..."
                    : "Retrieving indexed evidence and querying provider..."
                }
              />
            )}

            {response && !isBusy && (
              <div className="space-y-4">
                <Card variant="elevated" className="overflow-hidden border-[var(--accent-border)]">
                  <CardHeader
                    title={response.preview_only ? "Payload Preview" : "Assistant Response"}
                    description={`${response.provider} / ${response.model} · ${response.citations.length} ${response.citations.length === 1 ? "citation" : "citations"}`}
                    icon={<Bot className="h-4 w-4 text-[var(--accent-text)]" />}
                    actions={
                      <div className="flex items-center gap-2">
                        <Badge tone={response.external ? "warning" : "success"}>
                          {response.external ? "External" : "Local"}
                        </Badge>
                        <CopyButton text={response.answer} label="Copy answer" />
                      </div>
                    }
                  />
                  <div className="space-y-3 p-4">
                    {response.insufficient_evidence && (
                      <AlertBanner tone="warning" title="Insufficient repository evidence">
                        Repozen refused to guess without matching indexed source chunks. Try a more
                        specific symbol, file name, or module term.
                      </AlertBanner>
                    )}
                    <div className="whitespace-pre-wrap text-[13px] leading-relaxed text-[var(--text-primary)]">
                      {response.answer}
                    </div>
                    <p className="flex items-center gap-1.5 border-t border-[var(--border-subtle)] pt-2.5 text-[11px] text-[var(--text-muted)]">
                      <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--warning-text)]" aria-hidden="true" />
                      <span>{response.disclaimer}</span>
                    </p>
                  </div>
                </Card>

                {response.outbound_payload && (
                  <Card className="space-y-2 p-4">
                    <h3 className="text-[13px] font-semibold text-[var(--text-primary)]">
                      Redacted Outbound Payload Preview
                    </h3>
                    <CodeBlock
                      code={JSON.stringify(response.outbound_payload, null, 2)}
                      language="json"
                      filename="outbound-payload.json"
                      maxHeight="340px"
                    />
                  </Card>
                )}

                {response.citations.length > 0 && (
                  <div className="space-y-2.5">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--text-muted)]">
                      Evidence Citations ({response.citations.length})
                    </h3>
                    {response.citations.map((c) => (
                      <Card key={c.id} className="overflow-hidden">
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] px-3.5 py-2 text-xs">
                          <div className="flex min-w-0 items-center gap-2 font-mono">
                            <FileCode2
                              className="h-3.5 w-3.5 shrink-0 text-[var(--accent-text)]"
                              aria-hidden="true"
                            />
                            <span className="truncate font-semibold text-[var(--accent-text)]">
                              [{c.id}] {c.path}:{c.start_line}-{c.end_line}
                            </span>
                          </div>
                          <div className="flex shrink-0 items-center gap-2 text-[11px]">
                            <span className="text-[var(--text-muted)]">{c.language}</span>
                            {c.commit_sha && (
                              <TechMetaPill tone="cyan">{c.commit_sha.slice(0, 12)}</TechMetaPill>
                            )}
                            <CopyButton text={c.excerpt} label="Copy" />
                            {repoId && (
                              <Link
                                to={`/repositories/${repoId}?tab=explorer&path=${encodeURIComponent(c.path)}&line=${c.start_line}`}
                                className="inline-flex items-center gap-0.5 font-sans font-medium text-[var(--accent-text)] hover:underline"
                              >
                                View
                                <ArrowUpRight className="h-3 w-3" aria-hidden="true" />
                              </Link>
                            )}
                          </div>
                        </div>
                        <CodeBlock
                          code={c.excerpt}
                          language={c.language}
                          startLine={c.start_line}
                          showLineNumbers={!/^\s*\d+:\s/.test(c.excerpt)}
                          showHeader={false}
                          maxHeight="260px"
                          className="rounded-none border-0"
                        />
                      </Card>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
