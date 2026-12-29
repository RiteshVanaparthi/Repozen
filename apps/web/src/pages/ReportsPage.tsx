import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  CheckCircle2,
  Download,
  FileCode,
  FileJson,
  FileSpreadsheet,
  FileText,
  Globe,
  Info,
  ShieldCheck,
} from "lucide-react";
import { apiDownload, apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { Repository } from "../types/api";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  ErrorBanner,
  FormField,
  GlassPanel,
  PageHeader,
  Select,
} from "../components/ui";
import { TechMetaPill } from "../components/SecurityVisuals";
import { useToast } from "../components/toast-context";
import { cn, formatDate, shortSha } from "../lib/utils";

type ReportFormat = "sarif" | "json" | "csv" | "html" | "pdf";

const FORMAT_OPTIONS: Array<{
  id: ReportFormat;
  label: string;
  spec: string;
  description: string;
  icon: React.ReactNode;
}> = [
  {
    id: "sarif",
    label: "SARIF",
    spec: "2.1.0",
    description: "GitHub Code Scanning & CI-compatible static analysis interchange.",
    icon: <FileCode className="h-4 w-4" aria-hidden="true" />,
  },
  {
    id: "json",
    label: "JSON",
    spec: "Structured",
    description: "Full machine-readable findings, priority breakdown, and provenance.",
    icon: <FileJson className="h-4 w-4" aria-hidden="true" />,
  },
  {
    id: "csv",
    label: "CSV",
    spec: "Spreadsheet",
    description: "Formula-safe tabular export for triage tracking and audit reviews.",
    icon: <FileSpreadsheet className="h-4 w-4" aria-hidden="true" />,
  },
  {
    id: "html",
    label: "HTML",
    spec: "Standalone",
    description: "Self-contained escaped security report ready to share internally.",
    icon: <Globe className="h-4 w-4" aria-hidden="true" />,
  },
  {
    id: "pdf",
    label: "PDF",
    spec: "Executive",
    description: "Printable summary artifact for stakeholders and compliance records.",
    icon: <FileText className="h-4 w-4" aria-hidden="true" />,
  },
];

const PROVENANCE_ITEMS = [
  "Latest scan timestamp & trigger context",
  "Indexed commit SHA per repository",
  "Enabled scanners & tool versions",
  "Skipped files, partial coverage & degraded notices",
  "Secret values masked in all export formats",
];

export function ReportsPage() {
  const { activeWorkspace } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const toast = useToast();

  const [repoId, setRepoId] = useState("");
  const [format, setFormat] = useState<ReportFormat>("sarif");
  const [statusMsg, setStatusMsg] = useState("");
  const [error, setError] = useState("");
  const [downloading, setDownloading] = useState(false);

  useEffect(() => {
    setRepoId("");
    setStatusMsg("");
    setError("");
  }, [wsId]);

  const reposQuery = useQuery<{ items: Repository[] }>({
    queryKey: ["repositories", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/repositories`),
    enabled: Boolean(wsId),
  });

  const repos = reposQuery.data?.items || [];
  const selectedRepo = repos.find((r) => r.id === repoId) || null;
  const selectedFormat = FORMAT_OPTIONS.find((item) => item.id === format)!;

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
      toast.success("Report exported", filename);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Export failed";
      setError(msg);
      toast.error("Export failed", msg);
    } finally {
      setDownloading(false);
    }
  }

  return (
    <div className="space-y-5">
      <GlassPanel variant="primary" rim>
        <div className="relative z-10 p-5 sm:p-6">
          <PageHeader
            eyebrow="Reporting Studio"
            title="Reports & Exports"
            description="Generate normalized security exports with complete scan provenance, commit SHA, tool versions, and coverage limitations."
            badge={
              <Badge tone="cyan">
                {selectedFormat.label} · {selectedFormat.spec}
              </Badge>
            }
          />
        </div>
      </GlassPanel>

      {error && <ErrorBanner error={new Error(error)} />}
      {statusMsg && (
        <AlertBanner tone="success" title="Export ready">
          {statusMsg}
        </AlertBanner>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Main export studio */}
        <div className="space-y-4 lg:col-span-8">
          <GlassPanel variant="primary" className="space-y-5 p-5 sm:p-6">
            <FormField
              label="Scope"
              htmlFor="report-scope-select"
              hint="Export across the entire workspace or narrow the report to a single repository."
            >
              <Select
                id="report-scope-select"
                value={repoId}
                onChange={(e) => setRepoId(e.target.value)}
              >
                <option value="">All repositories in workspace ({repos.length})</option>
                {repos.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.full_name}
                  </option>
                ))}
              </Select>
            </FormField>

            <div className="space-y-2.5">
              <div className="text-xs font-medium text-[var(--text-secondary)]">Export format</div>
              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 xl:grid-cols-3">
                {FORMAT_OPTIONS.map((opt) => {
                  const active = format === opt.id;
                  return (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setFormat(opt.id)}
                      aria-pressed={active}
                      className={cn(
                        "flex cursor-pointer flex-col items-start gap-2.5 rounded-[12px] p-4 text-left transition-all duration-150",
                        opt.id === "sarif" && "sm:col-span-2 xl:col-span-2",
                        active
                          ? "rz-nav-active shadow-[var(--shadow-sm)]"
                          : "rz-glass-interactive",
                      )}
                    >
                      <div className="flex w-full items-center justify-between gap-2">
                        <span
                          className={cn(
                            "flex h-8 w-8 items-center justify-center rounded-[9px] border",
                            active
                              ? "border-[var(--accent-bright)] bg-[var(--accent)] text-white shadow-[0_4px_12px_-4px_var(--accent-glow)]"
                              : "border-[var(--border-default)] bg-[var(--bg-surface)]/80 text-[var(--text-muted)]",
                          )}
                        >
                          {opt.icon}
                        </span>
                        <Badge tone={active ? "accent" : "neutral"}>{opt.spec}</Badge>
                      </div>
                      <div>
                        <div className="text-[13.5px] font-semibold text-[var(--text-primary)]">
                          {opt.label}
                        </div>
                        <p className="mt-0.5 text-[11.5px] leading-relaxed text-[var(--text-muted)]">
                          {opt.description}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--border-subtle)] pt-4">
              <div className="text-xs text-[var(--text-muted)]">
                Format:{" "}
                <strong className="text-[var(--text-primary)]">{selectedFormat.label}</strong> ·
                Scope:{" "}
                <strong className="text-[var(--text-primary)]">
                  {selectedRepo ? selectedRepo.full_name : "Workspace"}
                </strong>
              </div>
              <Button onClick={handleDownload} loading={downloading} disabled={!wsId}>
                {!downloading && <Download className="h-4 w-4" aria-hidden="true" />}
                <span>
                  {downloading ? "Generating..." : `Download ${format.toUpperCase()} report`}
                </span>
              </Button>
            </div>
          </GlassPanel>
        </div>

        {/* Right Live Specification Preview & Provenance Rail */}
        <div className="space-y-4 lg:col-span-4">
          <Card variant="subtle" className="overflow-hidden">
            <div className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)]/60 px-4 py-3">
              <div className="rz-eyebrow">Artifact Manifest Preview</div>
              <div className="mt-1.5 flex items-center justify-between gap-2">
                <span className="font-mono text-xs font-semibold text-[var(--text-primary)]">
                  repozen-report.{format}
                </span>
                <TechMetaPill tone="accent">{selectedFormat.spec}</TechMetaPill>
              </div>
            </div>
            <div className="space-y-2.5 p-4 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[var(--text-muted)]">Scope</span>
                <span className="truncate font-medium text-[var(--text-primary)]">
                  {selectedRepo ? selectedRepo.full_name : `Workspace (${repos.length} repos)`}
                </span>
              </div>
              {selectedRepo && (
                <>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-muted)]">Commit SHA</span>
                    <TechMetaPill tone="cyan">
                      {shortSha(selectedRepo.last_indexed_commit, 10)}
                    </TechMetaPill>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-muted)]">Last scanned</span>
                    <span className="text-[var(--text-primary)]">
                      {formatDate(selectedRepo.last_scanned_at)}
                    </span>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[var(--text-muted)]">Active findings</span>
                    <span className="tabular-nums font-mono font-semibold text-[var(--text-primary)]">
                      {selectedRepo.open_findings ?? 0}
                    </span>
                  </div>
                </>
              )}
              {!selectedRepo && (
                <div className="flex items-center gap-1.5 pt-1 text-[11px] text-[var(--text-muted)]">
                  <Info className="h-3.5 w-3.5 shrink-0 text-[var(--cyan-text)]" aria-hidden="true" />
                  <span>Includes every repository in {activeWorkspace?.name || "this workspace"}.</span>
                </div>
              )}
            </div>
          </Card>

          <Card variant="subtle" className="overflow-hidden">
            <CardHeader
              title="Provenance Included"
              description="Metadata embedded in every export"
              icon={<ShieldCheck className="h-4 w-4 text-[var(--success-text)]" />}
            />
            <ul className="space-y-2.5 p-4 text-xs text-[var(--text-secondary)]">
              {PROVENANCE_ITEMS.map((item) => (
                <li key={item} className="flex items-start gap-2">
                  <CheckCircle2
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--success-text)]"
                    aria-hidden="true"
                  />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>
    </div>
  );
}
