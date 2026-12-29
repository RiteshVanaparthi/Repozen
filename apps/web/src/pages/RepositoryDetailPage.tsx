import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronRight,
  Code2,
  FileCode2,
  Folder,
  FolderOpen,
  GitBranch,
  GitCommit,
  GitCompare,
  History,
  Info,
  LayoutGrid,
  Package,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type {
  CodeImportItem,
  CodeSymbolItem,
  DependencyItem,
  FindingSummary,
  Repository,
  Scan,
  ScanPolicyResult,
  TreeNode,
} from "../types/api";
import {
  Badge,
  Button,
  Card,
  CardHeader,
  CategoryBadge,
  ConfirmDialog,
  CopyButton,
  EmptyState,
  ErrorBanner,
  GlassPanel,
  LoadingBlock,
  PageHeader,
  Pagination,
  PartialCoverageBanner,
  PriorityBadge,
  ReachabilityBadge,
  SearchInput,
  Select,
  SeverityBadge,
  SkeletonTable,
  StatusBadge,
  Tabs,
} from "../components/ui";
import {
  RepositoryEmblem,
  ScanPipelineBar,
  TechMetaPill,
} from "../components/SecurityVisuals";
import { CodeBlock } from "../components/CodeBlock";
import { DependencyGraph } from "../components/DependencyGraph";
import { useToast } from "../components/toast-context";
import {
  cn,
  formatBytes,
  formatDate,
  formatRelativeTime,
  languageColor,
  shortSha,
} from "../lib/utils";

type TabKey = "overview" | "explorer" | "dependencies" | "findings" | "scans";

function filterTree(nodes: TreeNode[], term: string): TreeNode[] {
  const q = term.trim().toLowerCase();
  if (!q) return nodes;
  const out: TreeNode[] = [];
  for (const node of nodes) {
    if (node.type === "file") {
      if (node.path.toLowerCase().includes(q) || node.name.toLowerCase().includes(q)) {
        out.push(node);
      }
    } else {
      const children = filterTree(node.children || [], q);
      if (children.length > 0 || node.name.toLowerCase().includes(q)) {
        out.push({ ...node, children });
      }
    }
  }
  return out;
}

function extractLicenses(metadata: DependencyItem["metadata"]): string[] {
  const raw = metadata.license || metadata.licenses;
  if (!raw) return [];
  if (typeof raw === "string") return [raw];
  if (Array.isArray(raw)) {
    return raw
      .map((item) => (typeof item === "string" ? item : item?.type || item?.name || ""))
      .filter(Boolean);
  }
  return [raw.type || raw.name || ""].filter(Boolean);
}

function FileTreeNode({
  node,
  selectedPath,
  onSelect,
  depth = 0,
}: {
  node: TreeNode;
  selectedPath: string;
  onSelect: (path: string) => void;
  depth?: number;
}) {
  const [open, setOpen] = useState(depth < 2);
  if (node.type === "directory") {
    return (
      <div>
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="flex w-full cursor-pointer items-center gap-1.5 rounded-md px-1.5 py-1 text-left text-xs text-[var(--text-secondary)] transition-colors hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
        >
          {open ? (
            <ChevronDown className="h-3 w-3 shrink-0 text-[var(--text-faint)]" />
          ) : (
            <ChevronRight className="h-3 w-3 shrink-0 text-[var(--text-faint)]" />
          )}
          {open ? (
            <FolderOpen className="h-3.5 w-3.5 shrink-0 text-[var(--accent-text)]" />
          ) : (
            <Folder className="h-3.5 w-3.5 shrink-0 text-[var(--warning-text)]" />
          )}
          <span className="truncate font-medium">{node.name}</span>
        </button>
        {open && node.children && (
          <div className="ml-2.5 border-l border-[var(--border-subtle)] pl-1.5">
            {node.children.map((child) => (
              <FileTreeNode
                key={child.path}
                node={child}
                selectedPath={selectedPath}
                onSelect={onSelect}
                depth={depth + 1}
              />
            ))}
          </div>
        )}
      </div>
    );
  }
  const active = selectedPath === node.path;
  return (
    <button
      type="button"
      onClick={() => onSelect(node.path)}
      className={cn(
        "flex w-full cursor-pointer items-center gap-1.5 rounded-md px-1.5 py-1 text-left text-xs transition-colors",
        active
          ? "bg-[var(--accent-subtle)] font-medium text-[var(--accent-text)]"
          : "text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
      )}
    >
      <FileCode2
        className={cn(
          "h-3.5 w-3.5 shrink-0",
          active ? "text-[var(--accent-text)]" : "text-[var(--text-faint)]",
        )}
      />
      <span className="truncate">{node.name}</span>
    </button>
  );
}

function ScanDetailCard({
  scan,
  canWrite,
  onCancel,
}: {
  scan: Scan;
  canWrite: boolean;
  onCancel: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const detailQuery = useQuery<Scan>({
    queryKey: ["scan", scan.id],
    queryFn: () => apiFetch(`/scans/${scan.id}`),
    enabled: expanded,
  });

  const policy = (detailQuery.data?.stats?.security_policy ||
    scan.stats?.security_policy) as ScanPolicyResult | undefined;
  const runs = detailQuery.data?.scanner_runs || scan.scanner_runs || [];

  return (
    <Card className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-xs">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge status={scan.status} />
            <span className="inline-flex items-center gap-1 font-mono text-[var(--cyan-text)]">
              <GitCommit className="h-3 w-3" aria-hidden="true" />
              {shortSha(scan.commit_sha, 10)}
            </span>
            <Badge tone="neutral">{scan.trigger.replace(/_/g, " ")}</Badge>
            {policy && (
              <Badge tone={policy.status === "pass" ? "success" : "danger"}>
                {policy.status === "pass" ? (
                  <ShieldCheck className="h-3 w-3" />
                ) : (
                  <ShieldAlert className="h-3 w-3" />
                )}
                Policy: {policy.status}
              </Badge>
            )}
          </div>
          <p className="mt-1 text-[11px] text-[var(--text-muted)]">
            Scanners: <span className="text-[var(--text-secondary)]">{scan.scanners.join(", ")}</span>
            {" · "}
            {formatDate(scan.created_at)}
          </p>
          {scan.error && (
            <p className="mt-1 text-[11px] text-[var(--danger-text)]">{scan.error}</p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-2">
          {(scan.status === "queued" || scan.status === "running") && canWrite && (
            <Button size="xs" variant="secondary" onClick={onCancel}>
              Cancel
            </Button>
          )}
          <Button
            size="xs"
            variant="ghost"
            onClick={() => setExpanded((v) => !v)}
            aria-expanded={expanded}
          >
            {expanded ? "Hide details" : "Inspect"}
            {expanded ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
          </Button>
        </div>
      </div>

      {expanded && (
        <div className="space-y-3 border-t border-[var(--border-subtle)] bg-[var(--bg-inset)] px-4 py-3 text-xs">
          {detailQuery.isLoading ? (
            <p className="text-[var(--text-muted)]" role="status">
              Loading scanner run provenance...
            </p>
          ) : (
            <>
              {runs.length > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                    Scanner Runs
                  </div>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
                    {runs.map((run) => (
                      <div
                        key={run.id}
                        className="rounded-md border border-[var(--border-default)] bg-[var(--bg-surface)] p-2.5"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-[var(--text-primary)]">
                            {run.scanner}
                          </span>
                          <StatusBadge status={run.status} />
                        </div>
                        <p className="mt-1 font-mono text-[10px] text-[var(--text-muted)]">
                          version: {run.version || "built-in"} · exit: {run.exit_code ?? "—"}
                        </p>
                        {run.warnings.length > 0 && (
                          <ul className="mt-1.5 list-disc space-y-0.5 pl-4 text-[10px] text-[var(--warning-text)]">
                            {run.warnings.slice(0, 3).map((w, idx) => (
                              <li key={idx}>{w}</li>
                            ))}
                          </ul>
                        )}
                        {run.error && (
                          <p className="mt-1 text-[10px] text-[var(--danger-text)]">{run.error}</p>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {policy && (
                <div className="space-y-1.5">
                  <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                    Security Policy Evaluation
                  </div>
                  {policy.violations.length === 0 ? (
                    <p className="text-[var(--success-text)]">
                      All configured workspace policy checks passed.
                    </p>
                  ) : (
                    <ul className="space-y-1">
                      {policy.violations.slice(0, 10).map((v, idx) => (
                        <li
                          key={idx}
                          className="rounded border border-[var(--danger-border)] bg-[var(--danger-subtle)] px-2.5 py-1.5 text-[11px] text-[var(--danger-text)]"
                        >
                          <strong className="uppercase">{v.type.replace(/_/g, " ")}</strong>
                          {v.severity ? ` · severity ${v.severity} >= ${v.threshold}` : ""}
                          {v.package ? ` · ${v.package}` : ""}
                          {v.license ? ` (${v.license})` : ""}
                          {v.scanner ? ` · ${v.scanner}: ${v.status}` : ""}
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      )}
    </Card>
  );
}

export function RepositoryDetailPage() {
  const { id: repoId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { canWrite, canManage } = useAuth();
  const toast = useToast();

  const rawTab = searchParams.get("tab") as TabKey | null;
  const activeTab: TabKey =
    rawTab && ["overview", "explorer", "dependencies", "findings", "scans"].includes(rawTab)
      ? rawTab
      : "overview";

  const [selectedFile, setSelectedFile] = useState(searchParams.get("path") || "");
  const [treeFilter, setTreeFilter] = useState("");
  const [explorerPanel, setExplorerPanel] = useState<"tree" | "search" | "symbols">("tree");
  const [codeQuery, setCodeQuery] = useState("");
  const [symbolQuery, setSymbolQuery] = useState("");
  const [depQuery, setDepQuery] = useState("");
  const [depEco, setDepEco] = useState("");
  const [depDirect, setDepDirect] = useState("");
  const [depPage, setDepPage] = useState(1);
  const [findingSev, setFindingSev] = useState("");
  const [findingPage, setFindingPage] = useState(1);
  const [baseScanId, setBaseScanId] = useState("");
  const [headScanId, setHeadScanId] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [actionError, setActionError] = useState("");
  const [showTreeMobile, setShowTreeMobile] = useState(true);

  const highlightLineParam = searchParams.get("line");
  const highlightLine = highlightLineParam ? Number(highlightLineParam) : null;

  const setTab = (tab: TabKey) => {
    setSearchParams({ tab });
  };

  const repoQuery = useQuery<Repository>({
    queryKey: ["repository", repoId],
    queryFn: () => apiFetch(`/repositories/${repoId}`),
    enabled: Boolean(repoId),
    refetchInterval: (q) => (q.state.data?.active_job ? 2000 : false),
  });

  const treeQuery = useQuery<{ tree: TreeNode[]; file_count: number }>({
    queryKey: ["repository", repoId, "tree"],
    queryFn: () => apiFetch(`/repositories/${repoId}/tree`),
    enabled: Boolean(repoId) && activeTab === "explorer" && repoQuery.data?.status === "ready",
  });

  const fileQuery = useQuery<{
    path: string;
    language: string;
    line_count: number;
    content: string;
    symbols: CodeSymbolItem[];
    imports: CodeImportItem[];
  }>({
    queryKey: ["repository", repoId, "file", selectedFile],
    queryFn: () =>
      apiFetch(`/repositories/${repoId}/file?path=${encodeURIComponent(selectedFile)}`),
    enabled: Boolean(repoId && selectedFile) && activeTab === "explorer",
  });

  const searchQuery = useQuery<{
    items: { path: string; start_line: number; end_line: number; snippet: string }[];
    count: number;
  }>({
    queryKey: ["repository", repoId, "search", codeQuery],
    queryFn: () => apiFetch(`/repositories/${repoId}/search?q=${encodeURIComponent(codeQuery)}`),
    enabled: Boolean(repoId) && activeTab === "explorer" && codeQuery.trim().length >= 2,
  });

  const symbolsQuery = useQuery<{ items: CodeSymbolItem[]; total: number }>({
    queryKey: ["repository", repoId, "symbols", symbolQuery],
    queryFn: () =>
      apiFetch(`/repositories/${repoId}/symbols?q=${encodeURIComponent(symbolQuery)}&page_size=50`),
    enabled: Boolean(repoId) && activeTab === "explorer" && repoQuery.data?.status === "ready",
  });

  const depsQuery = useQuery<{
    items: DependencyItem[];
    total: number;
    stats: { total: number; direct: number; transitive: number };
    ecosystems: string[];
    malformed: boolean;
  }>({
    queryKey: ["repository", repoId, "deps", depQuery, depEco, depDirect, depPage],
    queryFn: () => {
      const p = new URLSearchParams({ page: String(depPage), page_size: "50" });
      if (depQuery) p.set("q", depQuery);
      if (depEco) p.set("ecosystem", depEco);
      if (depDirect) p.set("direct", depDirect);
      return apiFetch(`/repositories/${repoId}/dependencies?${p.toString()}`);
    },
    enabled: Boolean(repoId) && activeTab === "dependencies" && repoQuery.data?.status === "ready",
  });

  const graphQuery = useQuery<{
    nodes: { id: string; name: string; version: string | null; direct: boolean; vulnerable: boolean }[];
    edges: { id: string; source: string; target: string }[];
  }>({
    queryKey: ["repository", repoId, "deps-graph"],
    queryFn: () => apiFetch(`/repositories/${repoId}/dependencies/graph`),
    enabled: Boolean(repoId) && activeTab === "dependencies" && repoQuery.data?.status === "ready",
  });

  const findingsQuery = useQuery<{ items: FindingSummary[]; total: number }>({
    queryKey: ["repository", repoId, "findings", findingSev, findingPage],
    queryFn: () => {
      const p = new URLSearchParams({ page: String(findingPage), page_size: "50" });
      if (findingSev) p.set("severity", findingSev);
      return apiFetch(`/repositories/${repoId}/findings?${p.toString()}`);
    },
    enabled: Boolean(repoId) && activeTab === "findings",
  });

  const scansQuery = useQuery<{ items: Scan[] }>({
    queryKey: ["repository", repoId, "scans"],
    queryFn: () => apiFetch(`/repositories/${repoId}/scans`),
    enabled: Boolean(repoId) && activeTab === "scans",
    refetchInterval: (q) =>
      (q.state.data?.items || []).some((s) => s.status === "queued" || s.status === "running")
        ? 2000
        : false,
  });

  const compareQuery = useQuery<{
    summary: { new: number; reopened: number; resolved: number; unchanged: number };
    new: FindingSummary[];
    reopened: FindingSummary[];
    resolved: FindingSummary[];
  }>({
    queryKey: ["repository", repoId, "compare", baseScanId, headScanId],
    queryFn: () =>
      apiFetch(
        `/repositories/${repoId}/scans/compare?base=${encodeURIComponent(baseScanId)}&head=${encodeURIComponent(headScanId)}`,
      ),
    enabled: Boolean(repoId && baseScanId && headScanId && baseScanId !== headScanId),
  });

  const reindexMutation = useMutation({
    mutationFn: (force: boolean) =>
      apiFetch(`/repositories/${repoId}/index?force=${force ? "true" : "false"}`, {
        method: "POST",
      }),
    onSuccess: () => {
      setActionError("");
      queryClient.invalidateQueries({ queryKey: ["repository", repoId] });
      toast.info("Re-indexing queued");
    },
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : "Reindex failed"),
  });

  const scanMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/repositories/${repoId}/scans`, {
        method: "POST",
        body: JSON.stringify({}),
      }),
    onSuccess: () => {
      setActionError("");
      setTab("scans");
      queryClient.invalidateQueries({ queryKey: ["repository", repoId] });
      queryClient.invalidateQueries({ queryKey: ["repository", repoId, "scans"] });
      toast.success("Security scan queued");
    },
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : "Scan failed"),
  });

  const cancelScanMutation = useMutation({
    mutationFn: (scanId: string) => apiFetch(`/scans/${scanId}/cancel`, { method: "POST" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["repository", repoId, "scans"] });
      toast.info("Scan cancellation requested");
    },
    onError: (err: unknown) =>
      toast.error("Could not cancel scan", err instanceof Error ? err.message : undefined),
  });

  const deleteMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/repositories/${repoId}?confirm=${encodeURIComponent(repoQuery.data?.name || "")}`, {
        method: "DELETE",
      }),
    onSuccess: () => {
      toast.success("Repository deleted");
      navigate("/repositories");
    },
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : "Delete failed"),
  });

  const filteredTree = useMemo(
    () => filterTree(treeQuery.data?.tree || [], treeFilter),
    [treeQuery.data?.tree, treeFilter],
  );

  if (repoQuery.isLoading) return <LoadingBlock label="Loading repository..." />;
  if (repoQuery.error) {
    return <ErrorBanner error={repoQuery.error} onRetry={() => void repoQuery.refetch()} />;
  }

  const repo = repoQuery.data!;
  const snap = repo.latest_snapshot;
  const arch = snap?.stats?.architecture;
  const warnings = snap?.stats?.warnings || [];

  const handleOpenFile = (path: string) => {
    setSelectedFile(path);
    setShowTreeMobile(false);
  };

  return (
    <div className="space-y-5">
      {/* Liquid Glass Repository Identity Hero */}
      <GlassPanel variant="primary" rim>
        <div className="relative z-10 p-5 sm:p-6">
          <div className="flex items-start gap-3.5">
            <RepositoryEmblem
              provider={repo.provider}
              name={repo.full_name}
              size="lg"
              className="mt-5 hidden sm:flex"
            />
            <div className="min-w-0 flex-1">
              <PageHeader
                breadcrumbs={[
                  { label: "Repositories", to: "/repositories" },
                  { label: repo.full_name },
                ]}
                title={repo.full_name}
                badge={
                  <>
                    <StatusBadge status={repo.status} />
                    {snap && (
                      <Badge tone={snap.context === "pull_request" ? "cyan" : "neutral"}>
                        {snap.context === "pull_request" && snap.pr_number
                          ? `PR #${snap.pr_number} snapshot`
                          : `Default branch (${snap.ref || repo.default_branch})`}
                      </Badge>
                    )}
                  </>
                }
                description={
                  <span className="mt-1 inline-flex flex-wrap items-center gap-2 text-xs">
                    <TechMetaPill>{repo.provider.toUpperCase()}</TechMetaPill>
                    <TechMetaPill icon={<GitBranch className="h-3 w-3" aria-hidden="true" />}>
                      {repo.default_branch}
                    </TechMetaPill>
                    {repo.last_indexed_commit && (
                      <span className="inline-flex items-center gap-1">
                        <TechMetaPill
                          tone="cyan"
                          icon={<GitCommit className="h-3 w-3" aria-hidden="true" />}
                        >
                          {shortSha(repo.last_indexed_commit, 10)}
                        </TechMetaPill>
                        <CopyButton
                          text={repo.last_indexed_commit}
                          label="Copy SHA"
                          size="icon"
                          className="h-6 w-6"
                        />
                      </span>
                    )}
                    {repo.last_scanned_at && (
                      <span className="text-[11px] text-[var(--text-muted)]">
                        Last scan {formatRelativeTime(repo.last_scanned_at)}
                      </span>
                    )}
                  </span>
                }
                actions={
                  <div className="flex flex-wrap items-center gap-2">
                    {canWrite && (
                      <>
                        <Button
                          size="sm"
                          variant="secondary"
                          loading={reindexMutation.isPending}
                          onClick={() => reindexMutation.mutate(true)}
                        >
                          {!reindexMutation.isPending && (
                            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                          <span>Re-index</span>
                        </Button>
                        <Button
                          size="sm"
                          loading={scanMutation.isPending}
                          disabled={repo.status !== "ready"}
                          onClick={() => scanMutation.mutate()}
                        >
                          {!scanMutation.isPending && (
                            <Play className="h-3.5 w-3.5" aria-hidden="true" />
                          )}
                          <span>Run scan</span>
                        </Button>
                      </>
                    )}
                    {canManage && (
                      <Button
                        size="sm"
                        variant="secondary"
                        aria-label="Delete repository"
                        onClick={() => setDeleteOpen(true)}
                        className="text-[var(--danger-text)] hover:border-[var(--danger-border)] hover:bg-[var(--danger-subtle)]"
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                      </Button>
                    )}
                  </div>
                }
              />
            </div>
          </div>

          {repo.active_job && (
            <div className="mt-4 rounded-[12px] border border-[var(--cyan-border)] bg-[var(--cyan-subtle)] px-4 py-3 text-xs">
              <div className="mb-2 flex items-center justify-between gap-2">
                <span className="font-medium capitalize text-[var(--cyan-text)]">
                  {repo.active_job.type.replace(/_/g, " ")}: {repo.active_job.message}
                </span>
              </div>
              <ScanPipelineBar
                status={repo.active_job.status}
                progress={repo.active_job.progress}
              />
            </div>
          )}
        </div>
      </GlassPanel>

      {actionError && <ErrorBanner error={new Error(actionError)} />}

      <PartialCoverageBanner warnings={warnings} />

      <Tabs<TabKey>
        ariaLabel="Repository sections"
        active={activeTab}
        onChange={setTab}
        items={[
          { key: "overview", label: "Overview", icon: <LayoutGrid className="h-3.5 w-3.5" /> },
          { key: "explorer", label: "Code Explorer", icon: <Code2 className="h-3.5 w-3.5" /> },
          { key: "dependencies", label: "Dependencies", icon: <Package className="h-3.5 w-3.5" /> },
          {
            key: "findings",
            label: "Findings",
            count: repo.open_findings ?? 0,
            icon: <ShieldAlert className="h-3.5 w-3.5" />,
          },
          { key: "scans", label: "Scans & Compare", icon: <History className="h-3.5 w-3.5" /> },
        ]}
      />

      {/* OVERVIEW */}
      {activeTab === "overview" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <Card variant="glass" className="overflow-hidden lg:col-span-7">
              <CardHeader
                title="Indexed Architecture Summary"
                description={
                  snap ? `Snapshot ${shortSha(snap.commit_sha, 10)}` : "Awaiting initial index"
                }
                actions={
                  snap && (
                    <Badge tone="neutral">
                      {snap.context === "pull_request" && snap.pr_number
                        ? `PR #${snap.pr_number} snapshot`
                        : `Default branch (${snap.ref || repo.default_branch})`}
                    </Badge>
                  )
                }
              />
              {!snap ? (
                <div className="p-6 text-xs text-[var(--text-muted)]">
                  Repository has not completed indexing yet.
                </div>
              ) : (
                <div className="space-y-5 p-4">
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    {[
                      ["Files", snap.stats?.file_count ?? 0],
                      ["Symbols", snap.stats?.symbols ?? 0],
                      ["Dependencies", snap.stats?.dependencies ?? 0],
                      ["Indexed Size", formatBytes(snap.stats?.indexed_bytes ?? 0)],
                    ].map(([label, value]) => (
                      <div
                        key={String(label)}
                        className="rounded-[10px] border border-[var(--border-subtle)] bg-[var(--bg-inset)] p-3.5"
                      >
                        <div className="text-[11px] text-[var(--text-muted)]">{label}</div>
                        <div className="tabular-nums mt-1 text-lg font-semibold text-[var(--text-primary)]">
                          {value}
                        </div>
                      </div>
                    ))}
                  </div>

                  {arch?.frameworks && arch.frameworks.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                        Detected Frameworks
                      </div>
                      <div className="flex flex-wrap gap-1.5">
                        {arch.frameworks.map((fw) => (
                          <Badge key={fw} tone="accent">
                            {fw}
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}

                  {arch?.entry_points && arch.entry_points.length > 0 && (
                    <div className="space-y-2">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                        Entry Points
                      </div>
                      <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                        {arch.entry_points.slice(0, 8).map((ep) => (
                          <button
                            key={ep}
                            type="button"
                            onClick={() => {
                              setSelectedFile(ep);
                              setTab("explorer");
                            }}
                            className="flex cursor-pointer items-center gap-2 rounded-md border border-[var(--border-subtle)] bg-[var(--bg-inset)] px-2.5 py-1.5 text-left font-mono text-[11px] text-[var(--accent-text)] transition-colors hover:border-[var(--accent-border)] hover:bg-[var(--accent-subtle)]"
                          >
                            <FileCode2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
                            <span className="truncate">{ep}</span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </Card>

            <Card variant="subtle" className="overflow-hidden lg:col-span-5">
              <CardHeader
                title="Language Distribution & Coverage"
                description="Share of indexed source bytes by detected language"
              />
              <div className="space-y-4 p-4">
                {!arch?.languages?.length ? (
                  <p className="text-xs text-[var(--text-muted)]">
                    No language breakdown available.
                  </p>
                ) : (
                  <div className="space-y-2.5 text-xs">
                    {arch.languages.map((lang) => (
                      <div key={lang.language} className="space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-2 font-medium text-[var(--text-primary)]">
                            <span
                              className="h-2.5 w-2.5 rounded-xs"
                              style={{ backgroundColor: languageColor(lang.language) }}
                              aria-hidden="true"
                            />
                            {lang.language}
                          </span>
                          <span className="tabular-nums text-[11px] text-[var(--text-muted)]">
                            {lang.files} {lang.files === 1 ? "file" : "files"} · {lang.percent}%
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
                          <div
                            className="h-full rounded-full"
                            style={{
                              width: `${Math.max(2, lang.percent)}%`,
                              backgroundColor: languageColor(lang.language),
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {snap?.stats?.skipped && (
                  <div className="flex flex-wrap gap-x-4 gap-y-1 border-t border-[var(--border-subtle)] pt-3 text-[11px] text-[var(--text-muted)]">
                    <span>Ignored: {snap.stats.skipped.ignored ?? 0}</span>
                    <span>Binary: {snap.stats.skipped.binary ?? 0}</span>
                    <span>Too large: {snap.stats.skipped.too_large ?? 0}</span>
                  </div>
                )}
              </div>
            </Card>
          </div>
        </div>
      )}

      {/* CODE EXPLORER */}
      {activeTab === "explorer" && (
        <div className="space-y-3">
          <div className="flex items-center justify-between lg:hidden">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => setShowTreeMobile((v) => !v)}
            >
              <Folder className="h-3.5 w-3.5" />
              <span>{showTreeMobile ? "Hide files" : "Browse files"}</span>
            </Button>
            {selectedFile && (
              <span className="truncate pl-3 font-mono text-[11px] text-[var(--text-muted)]">
                {selectedFile}
              </span>
            )}
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            {/* Left IDE panel: Tree / Text Search / Symbols */}
            <Card
              variant="subtle"
              className={cn(
                "flex max-h-[680px] flex-col overflow-hidden lg:col-span-4 xl:col-span-3",
                !showTreeMobile && "hidden lg:flex",
              )}
            >
              <div className="border-b border-[var(--border-subtle)] p-2">
                <div className="grid grid-cols-3 gap-0.5 rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] p-0.5 text-[11px]">
                  {(
                    [
                      ["tree", "Files", Folder],
                      ["search", "Search", Search],
                      ["symbols", "Symbols", Code2],
                    ] as const
                  ).map(([id, label, Icon]) => (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setExplorerPanel(id)}
                      className={cn(
                        "flex cursor-pointer items-center justify-center gap-1 rounded py-1 font-medium transition-colors",
                        explorerPanel === id
                          ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]"
                          : "text-[var(--text-muted)] hover:text-[var(--text-primary)]",
                      )}
                    >
                      <Icon className="h-3 w-3" aria-hidden="true" />
                      <span>{label}</span>
                    </button>
                  ))}
                </div>
              </div>

              {explorerPanel === "tree" && (
                <div className="flex min-h-0 flex-1 flex-col">
                  <div className="border-b border-[var(--border-subtle)] p-2">
                    <SearchInput
                      value={treeFilter}
                      onChange={setTreeFilter}
                      placeholder={`Filter ${treeQuery.data?.file_count ?? 0} files...`}
                      ariaLabel="Filter file tree"
                    />
                  </div>
                  <div className="flex-1 overflow-y-auto p-2">
                    {treeQuery.isLoading ? (
                      <p className="py-6 text-center text-xs text-[var(--text-muted)]">
                        Loading file tree...
                      </p>
                    ) : filteredTree.length === 0 ? (
                      <p className="py-6 text-center text-xs text-[var(--text-muted)]">
                        No matching files.
                      </p>
                    ) : (
                      filteredTree.map((node) => (
                        <FileTreeNode
                          key={node.path}
                          node={node}
                          selectedPath={selectedFile}
                          onSelect={handleOpenFile}
                        />
                      ))
                    )}
                  </div>
                </div>
              )}

              {explorerPanel === "search" && (
                <div className="flex min-h-0 flex-1 flex-col">
                  <div className="border-b border-[var(--border-subtle)] p-2">
                    <SearchInput
                      value={codeQuery}
                      onChange={setCodeQuery}
                      placeholder="Search code text (min 2 chars)..."
                      ariaLabel="Search code text"
                    />
                  </div>
                  <div className="flex-1 space-y-1.5 overflow-y-auto p-2 text-xs">
                    {codeQuery.trim().length < 2 ? (
                      <p className="py-6 text-center text-[var(--text-muted)]">
                        Type at least 2 characters to run full-text code search.
                      </p>
                    ) : searchQuery.isLoading ? (
                      <p className="py-6 text-center text-[var(--text-muted)]">Searching...</p>
                    ) : (searchQuery.data?.items || []).length === 0 ? (
                      <p className="py-6 text-center text-[var(--text-muted)]">No matches found.</p>
                    ) : (
                      searchQuery.data!.items.map((item, idx) => (
                        <button
                          key={idx}
                          type="button"
                          onClick={() => handleOpenFile(item.path)}
                          className="block w-full cursor-pointer rounded-md border border-transparent p-2 text-left transition-colors hover:border-[var(--border-default)] hover:bg-[var(--bg-subtle)]"
                        >
                          <div className="truncate font-mono text-[11px] font-semibold text-[var(--accent-text)]">
                            {item.path}:{item.start_line}
                          </div>
                          <pre className="mt-1 truncate font-mono text-[11px] text-[var(--text-muted)]">
                            {item.snippet}
                          </pre>
                        </button>
                      ))
                    )}
                  </div>
                </div>
              )}

              {explorerPanel === "symbols" && (
                <div className="flex min-h-0 flex-1 flex-col">
                  <div className="border-b border-[var(--border-subtle)] p-2">
                    <SearchInput
                      value={symbolQuery}
                      onChange={setSymbolQuery}
                      placeholder="Filter symbols by name..."
                      ariaLabel="Search symbols"
                    />
                  </div>
                  <div className="flex-1 space-y-1 overflow-y-auto p-2 text-xs">
                    {(symbolsQuery.data?.items || []).slice(0, 40).map((s, idx) => (
                      <button
                        key={s.id || idx}
                        type="button"
                        onClick={() => s.path && handleOpenFile(s.path)}
                        className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left transition-colors hover:bg-[var(--bg-subtle)]"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-mono text-[11px] text-[var(--text-primary)]">
                            <span className="mr-1 text-[var(--cyan-text)]">{s.kind}</span>
                            {s.qualified_name}
                          </div>
                          <div className="truncate font-mono text-[10px] text-[var(--text-faint)]">
                            {s.path}:{s.start_line}
                          </div>
                        </div>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </Card>

            {/* Right IDE viewer */}
            <div className="min-w-0 space-y-3 lg:col-span-8 xl:col-span-9">
              {!selectedFile ? (
                <EmptyState
                  icon={<Code2 className="h-5 w-5" />}
                  title="Select a file to inspect"
                  description="Choose a file from the directory tree, run full-text code search, or jump to an extracted AST symbol."
                />
              ) : fileQuery.isLoading ? (
                <LoadingBlock label={`Loading ${selectedFile}...`} />
              ) : fileQuery.error ? (
                <ErrorBanner error={fileQuery.error} />
              ) : fileQuery.data ? (
                <>
                  <CodeBlock
                    code={fileQuery.data.content}
                    language={fileQuery.data.language}
                    filename={fileQuery.data.path}
                    commitSha={repo.last_indexed_commit}
                    highlightLine={highlightLine}
                    maxHeight="580px"
                  />

                  {(fileQuery.data.imports.length > 0 || fileQuery.data.symbols.length > 0) && (
                    <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                      {fileQuery.data.imports.length > 0 && (
                        <Card className="p-3">
                          <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                            Imports ({fileQuery.data.imports.length})
                          </div>
                          <div className="flex flex-wrap gap-1.5">
                            {fileQuery.data.imports.slice(0, 18).map((imp, idx) => (
                              <span
                                key={idx}
                                className="rounded border border-[var(--border-default)] bg-[var(--bg-inset)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--text-secondary)]"
                              >
                                {imp.module}
                              </span>
                            ))}
                          </div>
                        </Card>
                      )}
                      {fileQuery.data.symbols.length > 0 && (
                        <Card className="p-3">
                          <div className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                            Symbols ({fileQuery.data.symbols.length})
                          </div>
                          <div className="max-h-36 space-y-1 overflow-y-auto text-[11px]">
                            {fileQuery.data.symbols.slice(0, 20).map((sym, idx) => (
                              <div
                                key={sym.id || idx}
                                className="flex items-center justify-between gap-2 font-mono"
                              >
                                <span className="truncate text-[var(--text-secondary)]">
                                  <span className="mr-1.5 text-[var(--cyan-text)]">{sym.kind}</span>
                                  {sym.qualified_name}
                                </span>
                                <span className="tabular-nums shrink-0 text-[var(--text-faint)]">
                                  L{sym.start_line}
                                </span>
                              </div>
                            ))}
                          </div>
                        </Card>
                      )}
                    </div>
                  )}
                </>
              ) : null}
            </div>
          </div>
        </div>
      )}

      {/* DEPENDENCIES & GRAPH */}
      {activeTab === "dependencies" && (
        <div className="space-y-4">
          {depsQuery.data?.stats && (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
              {[
                ["Total Packages", depsQuery.data.stats.total],
                ["Direct", depsQuery.data.stats.direct],
                ["Transitive", depsQuery.data.stats.transitive],
                ["Graph Edges", graphQuery.data?.edges.length ?? 0],
              ].map(([label, val]) => (
                <Card key={String(label)} variant="subtle" className="px-4 py-3.5">
                  <div className="text-[11px] font-medium text-[var(--text-muted)]">{label}</div>
                  <div className="tabular-nums mt-1 text-2xl font-semibold tracking-[-0.03em] text-[var(--text-primary)]">
                    {val}
                  </div>
                </Card>
              ))}
            </div>
          )}

          <Card variant="subtle" className="flex flex-wrap items-center gap-2 p-3">
            <SearchInput
              value={depQuery}
              onChange={(val) => {
                setDepQuery(val);
                setDepPage(1);
              }}
              placeholder="Search packages..."
              ariaLabel="Search dependencies"
              className="min-w-[200px] flex-1"
            />
            <Select
              aria-label="Filter ecosystem"
              value={depEco}
              onChange={(e) => {
                setDepEco(e.target.value);
                setDepPage(1);
              }}
              fullWidth={false}
              compact
              className="min-w-[142px]"
            >
              <option value="">All ecosystems</option>
              {(depsQuery.data?.ecosystems || []).map((eco) => (
                <option key={eco} value={eco}>
                  {eco}
                </option>
              ))}
            </Select>
            <Select
              aria-label="Filter relationship"
              value={depDirect}
              onChange={(e) => {
                setDepDirect(e.target.value);
                setDepPage(1);
              }}
              fullWidth={false}
              compact
              className="min-w-[158px]"
            >
              <option value="">Direct &amp; transitive</option>
              <option value="true">Direct only</option>
              <option value="false">Transitive only</option>
            </Select>
          </Card>

          <div className="flex items-start gap-2 rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] px-3 py-2 text-[11px] text-[var(--text-muted)]">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--cyan-text)]" aria-hidden="true" />
            <span>
              Reachability badges distinguish cautiously between matching entry-point imports
              (<em>probable</em>), source imports (<em>appears used</em>), and no match (<em>unknown</em>).
              Static import evidence never proves execution of a vulnerable function.
            </span>
          </div>

          <Card className="overflow-hidden">
            {depsQuery.isLoading ? (
              <LoadingBlock label="Loading dependencies..." />
            ) : (depsQuery.data?.items || []).length === 0 ? (
              <EmptyState
                compact
                icon={<Package className="h-5 w-5" />}
                title="No dependencies found"
                description="No supported package manifests matched the current filters."
              />
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[760px] text-left text-xs">
                    <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
                      <tr>
                        <th className="px-4 py-2.5">Package</th>
                        <th className="px-4 py-2.5">Version</th>
                        <th className="px-4 py-2.5">Ecosystem</th>
                        <th className="px-4 py-2.5">Scope</th>
                        <th className="px-4 py-2.5">Status</th>
                        <th className="px-4 py-2.5">Reachability</th>
                        <th className="px-4 py-2.5">Manifest / Chain</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-subtle)]">
                      {depsQuery.data!.items.map((dep) => {
                        const licenses = extractLicenses(dep.metadata);
                        return (
                          <tr
                            key={dep.id}
                            className="transition-colors hover:bg-[var(--bg-subtle)]/40"
                          >
                            <td className="px-4 py-2.5">
                              <div className="font-mono font-medium text-[var(--text-primary)]">
                                {dep.name}
                              </div>
                              {licenses.length > 0 && (
                                <div className="mt-0.5 text-[10px] text-[var(--text-faint)]">
                                  {licenses.join(", ")}
                                </div>
                              )}
                            </td>
                            <td className="px-4 py-2.5 font-mono text-[var(--text-secondary)]">
                              {dep.version || dep.requirement || "—"}
                            </td>
                            <td className="px-4 py-2.5">
                              <Badge tone="neutral">{dep.ecosystem}</Badge>
                            </td>
                            <td className="px-4 py-2.5 text-[var(--text-muted)]">
                              {dep.direct ? "Direct" : "Transitive"}
                            </td>
                            <td className="px-4 py-2.5">
                              <div className="flex flex-wrap items-center gap-1.5">
                                {dep.vulnerable ? (
                                  <Link
                                    to={`/findings/${dep.finding_ids[0]}`}
                                    className="inline-flex items-center rounded-md border border-[var(--sev-critical-border)] bg-[var(--sev-critical-bg)] px-2 py-0.5 text-[11px] font-semibold text-[var(--sev-critical-text)] hover:underline"
                                  >
                                    Vulnerable ({dep.finding_ids.length})
                                  </Link>
                                ) : (
                                  <span className="text-[11px] font-medium text-[var(--success-text)]">
                                    No known vuln
                                  </span>
                                )}
                                {dep.metadata?.outdated === true && (
                                  <Badge tone="warning">
                                    Outdated{dep.metadata.latest_version ? ` → ${dep.metadata.latest_version}` : ""}
                                  </Badge>
                                )}
                              </div>
                            </td>
                            <td className="px-4 py-2.5">
                              <ReachabilityBadge status={dep.metadata?.reachability?.status} />
                            </td>
                            <td className="px-4 py-2.5 font-mono text-[11px] text-[var(--text-muted)]">
                              <div className="truncate max-w-[240px]">{dep.manifest_path}</div>
                              {dep.metadata?.chain && dep.metadata.chain.length > 1 && (
                                <div className="mt-0.5 truncate max-w-[240px] text-[10px] text-[var(--text-faint)]">
                                  {dep.metadata.chain.join(" → ")}
                                </div>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
                <Pagination
                  page={depPage}
                  pageSize={50}
                  total={depsQuery.data!.total}
                  onPageChange={setDepPage}
                />
              </>
            )}
          </Card>

          {graphQuery.data && (
            <DependencyGraph nodes={graphQuery.data.nodes} edges={graphQuery.data.edges} />
          )}
        </div>
      )}

      {/* REPOSITORY FINDINGS */}
      {activeTab === "findings" && (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Select
              aria-label="Filter repository findings by severity"
              value={findingSev}
              onChange={(e) => {
                setFindingSev(e.target.value);
                setFindingPage(1);
              }}
              fullWidth={false}
              compact
              className="min-w-[140px]"
            >
              <option value="">All severities</option>
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
              <option value="info">Info</option>
            </Select>
            <span className="tabular-nums text-xs text-[var(--text-muted)]">
              {findingsQuery.data?.total ?? 0} findings in repository
            </span>
          </div>

          {findingsQuery.isLoading ? (
            <SkeletonTable rows={5} />
          ) : (findingsQuery.data?.items || []).length === 0 ? (
            <EmptyState
              compact
              icon={<ShieldAlert className="h-5 w-5" />}
              title="No findings recorded"
              description="Run a scan to check dependencies, secrets, and static analysis rules."
            />
          ) : (
            <Card className="overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full min-w-[700px] text-left text-xs">
                  <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
                    <tr>
                      <th className="px-4 py-2.5">Severity</th>
                      <th className="px-4 py-2.5">Priority</th>
                      <th className="px-4 py-2.5">Finding</th>
                      <th className="px-4 py-2.5">Category</th>
                      <th className="px-4 py-2.5">Status</th>
                      <th className="px-4 py-2.5">Location</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border-subtle)]">
                    {findingsQuery.data!.items.map((f) => (
                      <tr
                        key={f.id}
                        className="transition-colors hover:bg-[var(--bg-subtle)]/40"
                      >
                        <td className="px-4 py-2.5">
                          <SeverityBadge severity={f.severity} />
                        </td>
                        <td className="px-4 py-2.5">
                          <PriorityBadge score={f.priority_score} />
                        </td>
                        <td className="px-4 py-2.5">
                          <Link
                            to={`/findings/${f.id}`}
                            className="font-medium text-[var(--text-primary)] hover:text-[var(--accent-text)] hover:underline"
                          >
                            {f.title}
                          </Link>
                          <div className="mt-0.5 font-mono text-[10px] text-[var(--text-faint)]">
                            {f.scanner} · {f.rule_id}
                          </div>
                        </td>
                        <td className="px-4 py-2.5">
                          <CategoryBadge category={f.category} />
                        </td>
                        <td className="px-4 py-2.5">
                          <StatusBadge status={f.status} />
                        </td>
                        <td className="px-4 py-2.5 font-mono text-[11px] text-[var(--text-muted)]">
                          {f.path || "—"}
                          {f.start_line ? `:${f.start_line}` : ""}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <Pagination
                page={findingPage}
                pageSize={50}
                total={findingsQuery.data!.total}
                onPageChange={setFindingPage}
              />
            </Card>
          )}
        </div>
      )}

      {/* SCANS & COMPARE */}
      {activeTab === "scans" && (
        <div className="space-y-4">
          <div className="space-y-2.5">
            <h2 className="text-[13px] font-semibold text-[var(--text-primary)]">Scan History</h2>
            {scansQuery.isLoading ? (
              <LoadingBlock label="Loading scans..." />
            ) : (scansQuery.data?.items || []).length === 0 ? (
              <EmptyState
                compact
                icon={<History className="h-5 w-5" />}
                title="No scans executed yet"
                description="Trigger a security scan to analyze dependencies, detect secrets, and run static analysis rules."
                action={
                  canWrite && repo.status === "ready" ? (
                    <Button size="sm" onClick={() => scanMutation.mutate()}>
                      <Play className="h-3.5 w-3.5" />
                      Run first scan
                    </Button>
                  ) : undefined
                }
              />
            ) : (
              scansQuery.data!.items.map((s) => (
                <ScanDetailCard
                  key={s.id}
                  scan={s}
                  canWrite={canWrite}
                  onCancel={() => cancelScanMutation.mutate(s.id)}
                />
              ))
            )}
          </div>

          {(scansQuery.data?.items || []).length >= 2 && (
            <Card className="overflow-hidden">
              <CardHeader
                title="Compare Two Scans"
                description="Identify newly introduced, reopened, and resolved findings between snapshots"
                icon={<GitCompare className="h-4 w-4" />}
              />
              <div className="space-y-4 p-4">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <Select
                    value={baseScanId}
                    onChange={(e) => setBaseScanId(e.target.value)}
                    aria-label="Base scan"
                    className="h-9 text-xs"
                  >
                    <option value="">Select base scan...</option>
                    {scansQuery.data!.items.map((s) => (
                      <option key={s.id} value={s.id}>
                        {shortSha(s.commit_sha, 8)} · {formatDate(s.created_at)}
                      </option>
                    ))}
                  </Select>
                  <Select
                    value={headScanId}
                    onChange={(e) => setHeadScanId(e.target.value)}
                    aria-label="Head scan"
                    className="h-9 text-xs"
                  >
                    <option value="">Select head scan...</option>
                    {scansQuery.data!.items.map((s) => (
                      <option key={s.id} value={s.id}>
                        {shortSha(s.commit_sha, 8)} · {formatDate(s.created_at)}
                      </option>
                    ))}
                  </Select>
                </div>

                {compareQuery.data && (
                  <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                    <div className="rounded-md border border-[var(--sev-critical-border)] bg-[var(--sev-critical-bg)] p-3">
                      <div className="text-[11px] text-[var(--sev-critical-text)]">New</div>
                      <div className="tabular-nums mt-0.5 text-lg font-semibold text-[var(--sev-critical-text)]">
                        {compareQuery.data.summary.new}
                      </div>
                    </div>
                    <div className="rounded-md border border-[var(--sev-high-border)] bg-[var(--sev-high-bg)] p-3">
                      <div className="text-[11px] text-[var(--sev-high-text)]">Reopened</div>
                      <div className="tabular-nums mt-0.5 text-lg font-semibold text-[var(--sev-high-text)]">
                        {compareQuery.data.summary.reopened}
                      </div>
                    </div>
                    <div className="rounded-md border border-[var(--success-border)] bg-[var(--success-subtle)] p-3">
                      <div className="text-[11px] text-[var(--success-text)]">Resolved</div>
                      <div className="tabular-nums mt-0.5 text-lg font-semibold text-[var(--success-text)]">
                        {compareQuery.data.summary.resolved}
                      </div>
                    </div>
                    <div className="rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] p-3">
                      <div className="text-[11px] text-[var(--text-muted)]">Unchanged</div>
                      <div className="tabular-nums mt-0.5 text-lg font-semibold text-[var(--text-primary)]">
                        {compareQuery.data.summary.unchanged}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            </Card>
          )}
        </div>
      )}

      <ConfirmDialog
        open={deleteOpen}
        onClose={() => setDeleteOpen(false)}
        onConfirm={() => deleteMutation.mutate()}
        title="Delete Repository"
        confirmLabel="Delete permanently"
        confirmVariant="danger"
        confirmText={repo.name}
        isPending={deleteMutation.isPending}
        description={
          <>
            This permanently deletes <strong>{repo.full_name}</strong>, all indexed snapshots,
            scans, and findings. This action cannot be undone.
          </>
        }
      />
    </div>
  );
}
