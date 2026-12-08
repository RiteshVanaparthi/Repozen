import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Download, FileBarChart2, Info } from "lucide-react";
import { apiDownload, apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { Repository } from "../types/api";
import { Button, Card, ErrorBanner } from "../components/ui";

export function ReportsPage() {
  const { activeWorkspace } = useAuth();
  const wsId = activeWorkspace?.id || "";

  const [repoId, setRepoId] = useState("");
  const [format, setFormat] = useState<"json" | "csv" | "sarif" | "html" | "pdf">("sarif");
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState(false);

  const reposQuery = useQuery<{ items: Repository[] }>({
    queryKey: ["repositories", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/repositories`),
    enabled: Boolean(wsId),
  });

  async function handleDownload() {
    if (!wsId) return;
    setError("");
    setStatusMsg("");
    setDownloading(true);
    try {
      const endpoint =
        format === "html" || format === "pdf"
          ? `/workspaces/${wsId}/reports`
          : `/workspaces/${wsId}/exports`;
      const filename = await apiDownload(endpoint, {
        method: "POST",
        body: JSON.stringify({
          format,
          repository_id: repoId || undefined,
        }),
      });
      setStatusMsg(`Downloaded ${filename}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Export failed");
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Reports &amp; Exports</h1>
        <p className="text-xs text-slate-600 dark:text-slate-400">
          Export normalised findings with scan provenance, commit SHA, tool versions, and coverage limitations.
        </p>
      </div>

      <Card className="max-w-xl p-5 space-y-4">
        <div className="flex items-start gap-2 rounded border border-indigo-500/30 bg-indigo-500/5 p-3 text-xs text-slate-700 dark:text-slate-300">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-indigo-500" />
          <span>
            Every JSON, SARIF 2.1.0, HTML, and PDF report includes latest scan timestamp, commit
            SHA, active scanners, tool versions, skipped items, and limitations. Secrets remain masked.
          </span>
        </div>

        {error && <ErrorBanner error={new Error(error)} />}
        {statusMsg && (
          <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-2.5 text-xs text-emerald-600 dark:text-emerald-300">
            {statusMsg}
          </div>
        )}

        <div>
          <label className="mb-1 block text-xs font-medium">Scope</label>
          <select
            value={repoId}
            onChange={(e) => setRepoId(e.target.value)}
            className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
          >
            <option value="">All repositories in workspace</option>
            {(reposQuery.data?.items || []).map((r) => (
              <option key={r.id} value={r.id}>
                {r.full_name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="mb-1 block text-xs font-medium">Format</label>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-5">
            {(["sarif", "json", "csv", "html", "pdf"] as const).map((fmt) => (
              <button
                key={fmt}
                type="button"
                onClick={() => setFormat(fmt)}
                className={`flex items-center justify-center gap-1.5 rounded border px-3 py-2 text-xs font-semibold uppercase ${
                  format === fmt
                    ? "border-indigo-500 bg-indigo-600 text-white"
                    : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200"
                }`}
              >
                <FileBarChart2 className="h-3.5 w-3.5" />
                <span>{fmt}</span>
              </button>
            ))}
          </div>
        </div>

        <Button onClick={handleDownload} disabled={downloading || !wsId}>
          <Download className="h-4 w-4" />
          <span>{downloading ? "Generating..." : `Download ${format.toUpperCase()} report`}</span>
        </Button>
      </Card>
    </div>
  );
}
