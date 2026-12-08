import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronDown,
  ChevronRight,
  Code2,
  FileCode2,
  Folder,
  GitCommit,
  Package,
  Play,
  RefreshCw,
  Search,
  ShieldAlert,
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
  TreeNode,
} from "../types/api";
import {
  Button,
  Card,
  CategoryBadge,
  EmptyState,
  ErrorBanner,
  LoadingBlock,
  Modal,
  PartialCoverageBanner,
  PriorityBadge,
  SeverityBadge,
  StatusBadge,
} from "../components/ui";
import { formatBytes, formatDate } from "../lib/utils";

type TabKey = "overview" | "explorer" | "dependencies" | "findings" | "scans";

function FileTreeNode({
  node,
  selectedPath,
  onSelect,
}: {
  node: TreeNode;
  selectedPath: string;
  onSelect: (path: string) => void;
}) {
  const [open, setOpen] = useState(true);
  if (node.type === "directory") {
    return (
      <div>
        <button
          type="button"
          onClick={() => setOpen((o) => !o)}
          className="flex w-full items-center gap-1 rounded px-1.5 py-1 text-left text-xs hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          {open ? <ChevronDown className="h-3 w-3 shrink-0" /> : <ChevronRight className="h-3 w-3 shrink-0" />}
          <Folder className="h-3.5 w-3.5 shrink-0 text-amber-500" />
          <span className="truncate font-medium">{node.name}</span>
        </button>
        {open && node.children && (
          <div className="ml-3 border-l border-slate-200 pl-1.5 dark:border-slate-800">
            {node.children.map((child) => (
              <FileTreeNode
                key={child.path}
                node={child}
                selectedPath={selectedPath}
                onSelect={onSelect}
              />
            ))}
          </div>
        )}
      </div>
    );
  }
  return (
    <button
      type="button"
      onClick={() => onSelect(node.path)}
      className={`flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left text-xs ${
        selectedPath === node.path
          ? "bg-indigo-600/15 font-semibold text-indigo-600 dark:text-indigo-300"
          : "text-slate-700 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
      }`}
    >
      <FileCode2 className="h-3.5 w-3.5 shrink-0 text-slate-400" />
      <span className="truncate">{node.name}</span>
    </button>
  );
}

export function RepositoryDetailPage() {
  const { id: repoId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { canWrite, canManage } = useAuth();
  const activeTab = (searchParams.get("tab") as TabKey) || "overview";

  const [selectedFile, setSelectedFile] = useState(searchParams.get("path") || "");
  const [codeQuery, setCodeQuery] = useState("");
  const [symbolQuery, setSymbolQuery] = useState("");
  const [depQuery, setDepQuery] = useState("");
  const [depEco, setDepEco] = useState("");
  const [depDirect, setDepDirect] = useState<string>("");
  const [baseScanId, setBaseScanId] = useState("");
  const [headScanId, setHeadScanId] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [confirmName, setConfirmName] = useState("");
  const [actionError, setActionError] = useState("");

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
    queryKey: ["repository", repoId, "deps", depQuery, depEco, depDirect],
    queryFn: () => {
      const p = new URLSearchParams();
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
    queryKey: ["repository", repoId, "findings"],
    queryFn: () => apiFetch(`/repositories/${repoId}/findings?page_size=100`),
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
    },
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : "Scan failed"),
  });

  const cancelScanMutation = useMutation({
    mutationFn: (scanId: string) => apiFetch(`/scans/${scanId}/cancel`, { method: "POST" }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["repository", repoId, "scans"] }),
  });

  const deleteMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/repositories/${repoId}?confirm=${encodeURIComponent(confirmName)}`, {
        method: "DELETE",
      }),
    onSuccess: () => navigate("/repositories"),
    onError: (err: unknown) => setActionError(err instanceof Error ? err.message : "Delete failed"),
  });

  if (repoQuery.isLoading) return <LoadingBlock label="Loading repository..." />;
  if (repoQuery.error) {
    return <ErrorBanner error={repoQuery.error} onRetry={() => repoQuery.refetch()} />;
  }

  const repo = repoQuery.data!;
  const snap = repo.latest_snapshot;
  const arch = snap?.stats?.architecture;
  const warnings = snap?.stats?.warnings || [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold tracking-tight">{repo.full_name}</h1>
            <StatusBadge status={repo.status} />
          </div>
          <p className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <span className="uppercase">{repo.provider}</span>
            <span>&middot;</span>
            <span>Branch: {repo.default_branch}</span>
            {repo.last_indexed_commit && (
              <>
                <span>&middot;</span>
                <span className="inline-flex items-center gap-1 font-mono">
                  <GitCommit className="h-3 w-3" /> {repo.last_indexed_commit.slice(0, 10)}
                </span>
              </>
            )}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {canWrite && (
            <>
              <Button
                size="sm"
                variant="secondary"
                disabled={reindexMutation.isPending}
                onClick={() => reindexMutation.mutate(true)}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                <span>Re-index</span>
              </Button>
              <Button
                size="sm"
                disabled={scanMutation.isPending || repo.status !== "ready"}
                onClick={() => scanMutation.mutate()}
              >
                <Play className="h-3.5 w-3.5" />
                <span>Run scan</span>
              </Button>
            </>
          )}
          {canManage && (
            <Button size="sm" variant="danger" onClick={() => setDeleteOpen(true)}>
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      </div>

      {actionError && <ErrorBanner error={new Error(actionError)} />}

      {repo.active_job && (
        <Card className="border-indigo-500/30 bg-indigo-500/5 p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-medium text-indigo-600 dark:text-indigo-300">
              {repo.active_job.type.replace(/_/g, " ")}: {repo.active_job.message}
            </span>
            <span className="font-mono">{repo.active_job.progress}%</span>
          </div>
          <div className="mt-2 h-1.5 w-full overflow-hidden rounded bg-slate-200 dark:bg-slate-800">
            <div
              className="h-full bg-indigo-600 transition-all"
              style={{ width: `${repo.active_job.progress}%` }}
            />
          </div>
        </Card>
      )}

      <PartialCoverageBanner warnings={warnings} />

      <div className="flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800">
        {(
          [
            ["overview", "Overview"],
            ["explorer", "Code Explorer"],
            ["dependencies", "Dependencies"],
            ["findings", `Findings (${repo.open_findings ?? 0})`],
            ["scans", "Scans & Compare"],
          ] as [TabKey, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={`border-b-2 px-3 py-2 text-xs font-semibold transition-colors ${
              activeTab === key
                ? "border-indigo-600 text-indigo-600 dark:border-indigo-400 dark:text-indigo-300"
                : "border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-400 dark:hover:text-slate-100"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {activeTab === "overview" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card className="p-4 space-y-3">
            <h2 className="text-sm font-semibold">Indexed Architecture Summary</h2>
            {!snap ? (
              <p className="text-xs text-slate-500">Repository has not completed indexing yet.</p>
            ) : (
              <>
                <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                  <div>
                    <div className="text-slate-500">Files</div>
                    <div className="text-base font-bold">{snap.stats?.file_count ?? 0}</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Symbols</div>
                    <div className="text-base font-bold">{snap.stats?.symbols ?? 0}</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Dependencies</div>
                    <div className="text-base font-bold">{snap.stats?.dependencies ?? 0}</div>
                  </div>
                  <div>
                    <div className="text-slate-500">Size</div>
                    <div className="text-base font-bold">
                      {formatBytes(snap.stats?.indexed_bytes ?? 0)}
                    </div>
                  </div>
                </div>
                {arch?.frameworks && arch.frameworks.length > 0 && (
                  <div>
                    <div className="mb-1 text-xs font-medium text-slate-500">Detected Frameworks</div>
                    <div className="flex flex-wrap gap-1.5">
                      {arch.frameworks.map((fw) => (
                        <span
                          key={fw}
                          className="rounded bg-indigo-500/10 px-2 py-0.5 text-xs font-medium text-indigo-600 dark:text-indigo-300"
                        >
                          {fw}
                        </span>
                      ))}
                    </div>
                  </div>
                )}
                {arch?.entry_points && arch.entry_points.length > 0 && (
                  <div>
                    <div className="mb-1 text-xs font-medium text-slate-500">Entry Points</div>
                    <ul className="space-y-1 font-mono text-xs">
                      {arch.entry_points.slice(0, 8).map((ep) => (
                        <li key={ep}>
                          <button
                            type="button"
                            onClick={() => {
                              setSelectedFile(ep);
                              setTab("explorer");
                            }}
                            className="text-indigo-600 hover:underline dark:text-indigo-400"
                          >
                            {ep}
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </>
            )}
          </Card>

          <Card className="p-4 space-y-3">
            <h2 className="text-sm font-semibold">Language Distribution &amp; Coverage</h2>
            {!arch?.languages?.length ? (
              <p className="text-xs text-slate-500">No language breakdown available.</p>
            ) : (
              <div className="space-y-2 text-xs">
                {arch.languages.map((lang) => (
                  <div key={lang.language}>
                    <div className="flex justify-between">
                      <span className="font-medium">{lang.language}</span>
                      <span className="text-slate-500">
                        {lang.files} files ({lang.percent}%)
                      </span>
                    </div>
                    <div className="mt-1 h-1.5 w-full rounded bg-slate-200 dark:bg-slate-800">
                      <div
                        className="h-full rounded bg-indigo-600"
                        style={{ width: `${Math.max(2, lang.percent)}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            )}
            {snap?.stats?.skipped && (
              <div className="border-t border-slate-200 pt-2 text-[11px] text-slate-500 dark:border-slate-800">
                Skipped: ignored={snap.stats.skipped.ignored ?? 0}, binary=
                {snap.stats.skipped.binary ?? 0}, large={snap.stats.skipped.too_large ?? 0}
              </div>
            )}
          </Card>
        </div>
      )}

      {activeTab === "explorer" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <Card className="p-3">
              <div className="flex items-center gap-2">
                <Search className="h-4 w-4 text-slate-400" />
                <input
                  value={codeQuery}
                  onChange={(e) => setCodeQuery(e.target.value)}
                  placeholder="Search indexed code text (min 2 chars)..."
                  aria-label="Search code text"
                  className="w-full bg-transparent text-xs focus:outline-none"
                />
              </div>
              {searchQuery.data && codeQuery.trim().length >= 2 && (
                <div className="mt-2 max-h-40 space-y-1.5 overflow-y-auto border-t border-slate-200 pt-2 text-xs dark:border-slate-800">
                  {searchQuery.data.items.length === 0 ? (
                    <p className="text-slate-500">No matches found.</p>
                  ) : (
                    searchQuery.data.items.map((item, idx) => (
                      <button
                        key={idx}
                        type="button"
                        onClick={() => setSelectedFile(item.path)}
                        className="block w-full rounded p-1.5 text-left hover:bg-slate-100 dark:hover:bg-slate-800"
                      >
                        <div className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">
                          {item.path}:{item.start_line}
                        </div>
                        <pre className="mt-0.5 truncate text-[11px] text-slate-500">
                          {item.snippet}
                        </pre>
                      </button>
                    ))
                  )}
                </div>
              )}
            </Card>

            <Card className="p-3">
              <div className="flex items-center gap-2">
                <Code2 className="h-4 w-4 text-slate-400" />
                <input
                  value={symbolQuery}
                  onChange={(e) => setSymbolQuery(e.target.value)}
                  placeholder="Filter symbols by name..."
                  aria-label="Search symbols"
                  className="w-full bg-transparent text-xs focus:outline-none"
                />
              </div>
              <div className="mt-2 max-h-40 space-y-1 overflow-y-auto border-t border-slate-200 pt-2 text-xs dark:border-slate-800">
                {(symbolsQuery.data?.items || []).slice(0, 12).map((s, idx) => (
                  <button
                    key={s.id || idx}
                    type="button"
                    onClick={() => s.path && setSelectedFile(s.path)}
                    className="flex w-full items-center justify-between rounded px-1.5 py-1 text-left hover:bg-slate-100 dark:hover:bg-slate-800"
                  >
                    <span className="truncate font-mono">
                      <span className="text-slate-400">{s.kind}</span> {s.qualified_name}
                    </span>
                    <span className="ml-2 shrink-0 font-mono text-[11px] text-slate-500">
                      {s.path}:{s.start_line}
                    </span>
                  </button>
                ))}
              </div>
            </Card>
          </div>

          <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
            <Card className="max-h-[600px] overflow-y-auto p-3 lg:col-span-4">
              <h3 className="mb-2 text-xs font-semibold uppercase tracking-wider text-slate-500">
                File Tree ({treeQuery.data?.file_count ?? 0})
              </h3>
              {treeQuery.isLoading ? (
                <LoadingBlock label="Loading tree..." />
              ) : (
                (treeQuery.data?.tree || []).map((node) => (
                  <FileTreeNode
                    key={node.path}
                    node={node}
                    selectedPath={selectedFile}
                    onSelect={setSelectedFile}
                  />
                ))
              )}
            </Card>

            <Card className="max-h-[600px] overflow-auto p-4 lg:col-span-8">
              {!selectedFile ? (
                <EmptyState
                  title="Select a file"
                  description="Choose a file from the directory tree, search results, or symbol outline to inspect its source."
                />
              ) : fileQuery.isLoading ? (
                <LoadingBlock label={`Loading ${selectedFile}...`} />
              ) : fileQuery.error ? (
                <ErrorBanner error={fileQuery.error} />
              ) : fileQuery.data ? (
                <div className="space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2 dark:border-slate-800">
                    <span className="font-mono text-xs font-semibold">{fileQuery.data.path}</span>
                    <span className="text-xs text-slate-500">
                      {fileQuery.data.language} &middot; {fileQuery.data.line_count} lines
                    </span>
                  </div>
                  {fileQuery.data.imports.length > 0 && (
                    <div className="flex flex-wrap gap-1.5 text-[11px]">
                      <span className="text-slate-500">Imports:</span>
                      {fileQuery.data.imports.slice(0, 12).map((imp, idx) => (
                        <span
                          key={idx}
                          className="rounded border border-slate-200 px-1.5 py-0.5 font-mono dark:border-slate-800"
                        >
                          {imp.module}
                        </span>
                      ))}
                    </div>
                  )}
                  <pre className="overflow-x-auto rounded bg-slate-950 p-3 text-xs text-slate-100">
                    {fileQuery.data.content.split("\n").map((line, idx) => (
                      <div key={idx} className="table-row">
                        <span className="table-cell select-none pr-4 text-right text-slate-500">
                          {idx + 1}
                        </span>
                        <span className="table-cell whitespace-pre">{line}</span>
                      </div>
                    ))}
                  </pre>
                </div>
              ) : null}
            </Card>
          </div>
        </div>
      )}

      {activeTab === "dependencies" && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <input
              value={depQuery}
              onChange={(e) => setDepQuery(e.target.value)}
              placeholder="Search packages..."
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
            />
            <select
              value={depEco}
              onChange={(e) => setDepEco(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
            >
              <option value="">All ecosystems</option>
              {(depsQuery.data?.ecosystems || []).map((eco) => (
                <option key={eco} value={eco}>
                  {eco}
                </option>
              ))}
            </select>
            <select
              value={depDirect}
              onChange={(e) => setDepDirect(e.target.value)}
              className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
            >
              <option value="">Direct &amp; transitive</option>
              <option value="true">Direct only</option>
              <option value="false">Transitive only</option>
            </select>
            {depsQuery.data?.stats && (
              <span className="ml-auto text-xs text-slate-500">
                Total: {depsQuery.data.stats.total} (Direct: {depsQuery.data.stats.direct},
                Transitive: {depsQuery.data.stats.transitive}) &middot; Graph edges:{" "}
                {graphQuery.data?.edges.length ?? 0}
              </span>
            )}
          </div>

          <Card className="overflow-x-auto">
            {depsQuery.isLoading ? (
              <LoadingBlock label="Loading dependencies..." />
            ) : (depsQuery.data?.items || []).length === 0 ? (
              <EmptyState
                icon={<Package className="h-7 w-7" />}
                title="No dependencies found"
                description="No supported package manifests matched your filters."
              />
            ) : (
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/80">
                  <tr>
                    <th className="px-3 py-2.5">Package</th>
                    <th className="px-3 py-2.5">Version</th>
                    <th className="px-3 py-2.5">Ecosystem</th>
                    <th className="px-3 py-2.5">Relationship</th>
                    <th className="px-3 py-2.5">Status</th>
                    <th className="px-3 py-2.5">Manifest / Chain</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {depsQuery.data!.items.map((dep) => (
                    <tr key={dep.id}>
                      <td className="px-3 py-2 font-mono font-medium">{dep.name}</td>
                      <td className="px-3 py-2 font-mono">
                        {dep.version || dep.requirement || "—"}
                      </td>
                      <td className="px-3 py-2">{dep.ecosystem}</td>
                      <td className="px-3 py-2">{dep.direct ? "Direct" : "Transitive"}</td>
                      <td className="px-3 py-2 space-x-1">
                        {dep.vulnerable ? (
                          <Link
                            to={`/findings/${dep.finding_ids[0]}`}
                            className="inline-block rounded bg-rose-500/15 px-2 py-0.5 font-semibold text-rose-500 hover:underline"
                          >
                            Vulnerable ({dep.finding_ids.length})
                          </Link>
                        ) : (
                          <span className="text-emerald-500">No known vuln</span>
                        )}
                        {dep.metadata?.outdated === true && (
                          <span className="inline-block rounded bg-amber-500/15 px-2 py-0.5 text-amber-600 dark:text-amber-300">
                            Outdated (latest {dep.metadata.latest_version})
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-slate-500">
                        <div>{dep.manifest_path}</div>
                        {dep.metadata?.chain && dep.metadata.chain.length > 1 && (
                          <div className="truncate max-w-xs">
                            {dep.metadata.chain.join(" -> ")}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>

          {graphQuery.data && graphQuery.data.edges.length > 0 && (
            <Card className="p-4 space-y-3">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="text-sm font-semibold">Dependency Introduction Graph</h3>
                  <p className="text-xs text-slate-500">
                    Parent-to-child resolution edges persisted from lockfiles (
                    {graphQuery.data.nodes.length} packages, {graphQuery.data.edges.length} edges)
                  </p>
                </div>
              </div>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {(() => {
                  const nodeById = new Map(
                    graphQuery.data.nodes.map((node) => [node.id, node]),
                  );
                  return graphQuery.data.edges.slice(0, 24).map((edge) => {
                    const src = nodeById.get(edge.source);
                    const tgt = nodeById.get(edge.target);
                    if (!src || !tgt) return null;
                    return (
                      <div
                        key={edge.id}
                        className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs font-mono dark:border-slate-800"
                      >
                        <span className="truncate text-slate-700 dark:text-slate-300">
                          {src.name}
                          {src.version ? `@${src.version}` : ""}
                        </span>
                        <span className="text-slate-400 shrink-0">-&gt;</span>
                        <span
                          className={`truncate font-semibold ${
                            tgt.vulnerable
                              ? "text-rose-500"
                              : "text-slate-900 dark:text-slate-100"
                          }`}
                        >
                          {tgt.name}
                          {tgt.version ? `@${tgt.version}` : ""}
                        </span>
                      </div>
                    );
                  });
                })()}
              </div>
            </Card>
          )}
        </div>
      )}

      {activeTab === "findings" && (
        <Card className="overflow-x-auto">
          {findingsQuery.isLoading ? (
            <LoadingBlock label="Loading repository findings..." />
          ) : (findingsQuery.data?.items || []).length === 0 ? (
            <EmptyState
              icon={<ShieldAlert className="h-7 w-7" />}
              title="No findings recorded"
              description="Run a scan to check dependencies, secrets, and static analysis rules."
            />
          ) : (
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-200 bg-slate-50 dark:border-slate-800 dark:bg-slate-900/80">
                <tr>
                  <th className="px-3 py-2.5">Severity</th>
                  <th className="px-3 py-2.5">Priority</th>
                  <th className="px-3 py-2.5">Finding</th>
                  <th className="px-3 py-2.5">Category</th>
                  <th className="px-3 py-2.5">Status</th>
                  <th className="px-3 py-2.5">Location</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {findingsQuery.data!.items.map((f) => (
                  <tr key={f.id} className="hover:bg-slate-50 dark:hover:bg-slate-900/40">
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
          )}
        </Card>
      )}

      {activeTab === "scans" && (
        <div className="space-y-4">
          <Card className="p-4">
            <h2 className="mb-3 text-sm font-semibold">Scan History</h2>
            {scansQuery.isLoading ? (
              <LoadingBlock label="Loading scans..." />
            ) : (scansQuery.data?.items || []).length === 0 ? (
              <p className="text-xs text-slate-500">No scans executed yet.</p>
            ) : (
              <div className="space-y-2">
                {scansQuery.data!.items.map((s) => (
                  <div
                    key={s.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-200 p-3 text-xs dark:border-slate-800"
                  >
                    <div>
                      <div className="flex items-center gap-2">
                        <StatusBadge status={s.status} />
                        <span className="font-mono">{s.commit_sha.slice(0, 10) || "—"}</span>
                        <span className="text-slate-500">({s.trigger})</span>
                      </div>
                      <p className="mt-1 text-[11px] text-slate-500">
                        Scanners: {s.scanners.join(", ")} &middot; Created {formatDate(s.created_at)}
                      </p>
                      {s.error && <p className="mt-1 text-rose-500">{s.error}</p>}
                    </div>
                    {(s.status === "queued" || s.status === "running") && canWrite && (
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => cancelScanMutation.mutate(s.id)}
                      >
                        Cancel
                      </Button>
                    )}
                  </div>
                ))}
              </div>
            )}
          </Card>

          {(scansQuery.data?.items || []).length >= 2 && (
            <Card className="p-4 space-y-3">
              <h2 className="text-sm font-semibold">Compare Two Scans</h2>
              <div className="flex flex-wrap gap-2 text-xs">
                <select
                  value={baseScanId}
                  onChange={(e) => setBaseScanId(e.target.value)}
                  aria-label="Base scan"
                  className="rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-900"
                >
                  <option value="">Select base scan...</option>
                  {scansQuery.data!.items.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.commit_sha.slice(0, 8)} ({formatDate(s.created_at)})
                    </option>
                  ))}
                </select>
                <select
                  value={headScanId}
                  onChange={(e) => setHeadScanId(e.target.value)}
                  aria-label="Head scan"
                  className="rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-900"
                >
                  <option value="">Select head scan...</option>
                  {scansQuery.data!.items.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.commit_sha.slice(0, 8)} ({formatDate(s.created_at)})
                    </option>
                  ))}
                </select>
              </div>
              {compareQuery.data && (
                <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                  <div className="rounded border border-rose-500/30 bg-rose-500/10 p-2.5">
                    New: <strong>{compareQuery.data.summary.new}</strong>
                  </div>
                  <div className="rounded border border-orange-500/30 bg-orange-500/10 p-2.5">
                    Reopened: <strong>{compareQuery.data.summary.reopened}</strong>
                  </div>
                  <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-2.5">
                    Resolved: <strong>{compareQuery.data.summary.resolved}</strong>
                  </div>
                  <div className="rounded border border-slate-500/30 bg-slate-500/10 p-2.5">
                    Unchanged: <strong>{compareQuery.data.summary.unchanged}</strong>
                  </div>
                </div>
              )}
            </Card>
          )}
        </div>
      )}

      <Modal open={deleteOpen} onClose={() => setDeleteOpen(false)} title="Delete Repository">
        <div className="space-y-3 text-xs">
          <p>
            This permanently deletes <strong>{repo.full_name}</strong>, all indexed snapshots,
            scans, and findings. Type <code>{repo.name}</code> to confirm.
          </p>
          <input
            value={confirmName}
            onChange={(e) => setConfirmName(e.target.value)}
            placeholder={repo.name}
            className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
          />
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setDeleteOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              disabled={confirmName !== repo.name || deleteMutation.isPending}
              onClick={() => deleteMutation.mutate()}
            >
              Delete permanently
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
