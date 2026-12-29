import { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Bot, Eye, Lock, Send } from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { AIConfig, AIResponse, Repository, Scan } from "../types/api";
import { Button, Card, EmptyState, ErrorBanner, LoadingBlock } from "../components/ui";

export function AIAssistantPage() {
  const { activeWorkspace } = useAuth();
  const wsId = activeWorkspace?.id || "";

  const [repoId, setRepoId] = useState("");
  const [question, setQuestion] = useState("");
  const [previewOnly, setPreviewOnly] = useState(false);
  const [response, setResponse] = useState<AIResponse | null>(null);
  const [error, setError] = useState("");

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
  const latestScan = (scansQuery.data?.items || [])[0];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">AI Code &amp; Security Assistant</h1>
        <p className="text-xs text-slate-600 dark:text-slate-400">
          Grounded Q&amp;A with source citations, outbound payload inspection, and scan summaries.
        </p>
      </div>

      {/* Privacy status banner */}
      <Card
        className={`p-4 text-xs ${
          cfg?.available
            ? cfg.external
              ? "border-amber-500/40 bg-amber-500/5"
              : "border-emerald-500/40 bg-emerald-500/5"
            : "border-slate-300 dark:border-slate-700"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Lock className="h-4 w-4 text-indigo-500" />
            <div>
              <strong>
                Provider: {cfg?.provider || "disabled"}
                {cfg?.model ? ` (${cfg.model})` : ""}
              </strong>
              <p className="text-[11px] text-slate-600 dark:text-slate-400">
                {cfg?.available
                  ? cfg.external
                    ? "External AI enabled via explicit workspace opt-in. Secrets and credentials are redacted prior to transmission."
                    : "Local provider active. Code excerpts stay within your local/configured Ollama endpoint."
                  : cfg?.reason || "AI is disabled. Configure a provider in Settings -> AI Provider."}
              </p>
            </div>
          </div>
          <Link to="/settings" className="text-indigo-600 hover:underline dark:text-indigo-400">
            Configure in Settings
          </Link>
        </div>
      </Card>

      {repos.length === 0 ? (
        <EmptyState
          icon={<Bot className="h-8 w-8" />}
          title="No indexed repositories available"
          description="Upload or connect and index a repository before asking grounded questions."
        />
      ) : (
        <Card className="p-4 space-y-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (repoId && question.trim().length >= 3) askMutation.mutate(undefined);
            }}
            className="space-y-3"
          >
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <div>
                <label className="mb-1 block text-xs font-medium">Target repository</label>
                <select
                  required
                  value={repoId}
                  onChange={(e) => setRepoId(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                >
                  <option value="">Select an indexed repository...</option>
                  {repos.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.full_name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="flex items-end gap-2">
                <label className="flex items-center gap-2 rounded border border-slate-200 px-3 py-2 text-xs dark:border-slate-800">
                  <input
                    type="checkbox"
                    checked={previewOnly}
                    onChange={(e) => setPreviewOnly(e.target.checked)}
                  />
                  <Eye className="h-3.5 w-3.5 text-indigo-500" />
                  <span>Preview outbound payload only</span>
                </label>
                {latestScan && (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    disabled={!cfg?.available || summariseMutation.isPending}
                    onClick={() => summariseMutation.mutate(latestScan.id)}
                  >
                    Summarise Latest Scan
                  </Button>
                )}
              </div>
            </div>

            <div>
              <label className="mb-1 block text-xs font-medium">Question</label>
              <div className="flex gap-2">
                <input
                  required
                  minLength={3}
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                  placeholder="Where is authentication handled, or how does input reach eval()?"
                  className="flex-1 rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
                <Button
                  type="submit"
                  disabled={!cfg?.available || !repoId || askMutation.isPending}
                >
                  <Send className="h-4 w-4" />
                  <span>{previewOnly ? "Preview" : "Ask"}</span>
                </Button>
              </div>
            </div>
          </form>

          {error && <ErrorBanner error={new Error(error)} />}

          {response && (
            <div className="space-y-4 border-t border-slate-200 pt-4 dark:border-slate-800">
              {response.insufficient_evidence && (
                <div className="rounded border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-800 dark:text-amber-200">
                  Insufficient repository evidence — Repozen refused to guess without matching source chunks.
                </div>
              )}
              <div className="whitespace-pre-wrap text-sm leading-relaxed">{response.answer}</div>
              <p className="text-[11px] text-slate-500">{response.disclaimer}</p>

              {response.outbound_payload && (
                <div>
                  <h3 className="mb-1 text-xs font-semibold">Redacted Outbound Payload Preview</h3>
                  <pre className="max-h-72 overflow-auto rounded bg-slate-950 p-3 font-mono text-[11px] text-slate-100">
                    {JSON.stringify(response.outbound_payload, null, 2)}
                  </pre>
                </div>
              )}

              {response.citations.length > 0 && (
                <div className="space-y-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                    Evidence Citations ({response.citations.length})
                  </h3>
                  {response.citations.map((c) => (
                    <div
                      key={c.id}
                      className="rounded border border-slate-200 p-2.5 text-xs dark:border-slate-800"
                    >
                      <div className="mb-1 flex items-center justify-between font-mono font-semibold text-indigo-600 dark:text-indigo-400">
                        <span>
                          [{c.id}] {c.path}:{c.start_line}-{c.end_line}
                        </span>
                        <span className="text-[11px] text-slate-500">
                          {c.language} · {c.commit_sha.slice(0, 12)}
                        </span>
                      </div>
                      <pre className="overflow-x-auto rounded bg-slate-950 p-2 font-mono text-[11px] text-slate-100">
                        {c.excerpt}
                      </pre>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </Card>
      )}
    </div>
  );
}
