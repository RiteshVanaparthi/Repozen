import React, { useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpRight,
  FileArchive,
  FolderGit2,
  GitBranch,
  GitCommit,
  HardDrive,
  LayoutGrid,
  List,
  Plus,
  ShieldCheck,
  Upload,
  X,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { Repository } from "../types/api";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  FilterChips,
  FormField,
  GlassPanel,
  Input,
  Modal,
  PageHeader,
  SearchInput,
  Select,
  SkeletonTable,
  StatusBadge,
} from "../components/ui";
import { RepositoryEmblem, ScanPipelineBar } from "../components/SecurityVisuals";
import { useToast } from "../components/toast-context";
import {
  cn,
  formatBytes,
  formatRelativeTime,
  languageColor,
  shortSha,
} from "../lib/utils";

type SortKey = "updated" | "name" | "findings" | "size";

function LanguageBar({ languages }: { languages: Repository["languages"] }) {
  const entries = Object.entries(languages || {}).sort(([, a], [, b]) => b.percent - a.percent);
  if (entries.length === 0) return null;
  return (
    <div className="space-y-1.5">
      <div className="flex h-1.5 w-full overflow-hidden rounded-full bg-[var(--bg-subtle)]">
        {entries.slice(0, 5).map(([lang, info]) => (
          <div
            key={lang}
            style={{
              width: `${Math.max(3, info.percent)}%`,
              backgroundColor: languageColor(lang),
            }}
            title={`${lang}: ${info.percent}%`}
          />
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--text-muted)]">
        {entries.slice(0, 3).map(([lang, info]) => (
          <span key={lang} className="inline-flex items-center gap-1">
            <span
              className="h-2 w-2 rounded-full"
              style={{ backgroundColor: languageColor(lang) }}
              aria-hidden="true"
            />
            <span className="text-[var(--text-secondary)]">{lang}</span>
            <span className="tabular-nums">{info.percent}%</span>
          </span>
        ))}
      </div>
    </div>
  );
}

function FindingCountsPills({ repo }: { repo: Repository }) {
  const bySev = repo.findings_by_severity || {};
  const crit = bySev.critical || 0;
  const high = bySev.high || 0;
  const total = repo.open_findings ?? 0;

  if (total === 0) {
    return (
      <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-muted)]">
        <ShieldCheck className="h-3.5 w-3.5 text-[var(--success-text)]" aria-hidden="true" />
        <span>0 active</span>
      </span>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
      <span className="tabular-nums font-semibold text-[var(--text-primary)]">
        {total} active
      </span>
      {crit > 0 && (
        <span className="tabular-nums rounded border border-[var(--sev-critical-border)] bg-[var(--sev-critical-bg)] px-1.5 py-0.25 text-[10px] font-semibold text-[var(--sev-critical-text)]">
          {crit}C
        </span>
      )}
      {high > 0 && (
        <span className="tabular-nums rounded border border-[var(--sev-high-border)] bg-[var(--sev-high-bg)] px-1.5 py-0.25 text-[10px] font-semibold text-[var(--sev-high-text)]">
          {high}H
        </span>
      )}
    </div>
  );
}

export function RepositoriesPage() {
  const { activeWorkspace, canWrite } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();
  const toast = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [mode, setMode] = useState<"zip" | "github" | "local">("zip");
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [dragActive, setDragActive] = useState(false);
  const [repoName, setRepoName] = useState("");
  const [ghFullName, setGhFullName] = useState("");
  const [ghBranch, setGhBranch] = useState("");
  const [localPath, setLocalPath] = useState("");
  const [formError, setFormError] = useState("");

  // Client-side filters over real loaded repositories
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [providerFilter, setProviderFilter] = useState("");
  const [sortBy, setSortBy] = useState<SortKey>("updated");
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");

  const reposQuery = useQuery<{ items: Repository[] }>({
    queryKey: ["repositories", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/repositories`),
    enabled: Boolean(wsId),
    refetchInterval: (query) => {
      const items = query.state.data?.items || [];
      return items.some((r) => r.status === "indexing" || Boolean(r.active_job)) ? 2000 : false;
    },
  });

  const resetModal = () => {
    setZipFile(null);
    setRepoName("");
    setGhFullName("");
    setGhBranch("");
    setLocalPath("");
    setFormError("");
    setDragActive(false);
  };

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!zipFile) throw new Error("Choose a .zip archive first");
      const form = new FormData();
      form.append("file", zipFile);
      if (repoName.trim()) form.append("name", repoName.trim());
      return apiFetch(`/workspaces/${wsId}/repositories/upload`, {
        method: "POST",
        body: form,
      });
    },
    onSuccess: () => {
      setModalOpen(false);
      resetModal();
      queryClient.invalidateQueries({ queryKey: ["repositories", wsId] });
      toast.success("Archive uploaded", "Repository indexing has been queued.");
    },
    onError: (err: unknown) => setFormError(err instanceof Error ? err.message : "Upload failed"),
  });

  const githubMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/workspaces/${wsId}/repositories/github`, {
        method: "POST",
        body: JSON.stringify({
          full_name: ghFullName.trim(),
          branch: ghBranch.trim() || undefined,
        }),
      }),
    onSuccess: () => {
      setModalOpen(false);
      resetModal();
      queryClient.invalidateQueries({ queryKey: ["repositories", wsId] });
      toast.success("GitHub repository connected", "Tarball ingestion and indexing queued.");
    },
    onError: (err: unknown) =>
      setFormError(err instanceof Error ? err.message : "GitHub connect failed"),
  });

  const localMutation = useMutation({
    mutationFn: () =>
      apiFetch(`/workspaces/${wsId}/repositories/local`, {
        method: "POST",
        body: JSON.stringify({ path: localPath.trim(), name: repoName.trim() || undefined }),
      }),
    onSuccess: () => {
      setModalOpen(false);
      resetModal();
      queryClient.invalidateQueries({ queryKey: ["repositories", wsId] });
      toast.success("Local directory connected", "Indexing queued.");
    },
    onError: (err: unknown) =>
      setFormError(err instanceof Error ? err.message : "Local connect failed"),
  });

  const allRepos = useMemo(() => reposQuery.data?.items || [], [reposQuery.data]);
  const providers = useMemo(
    () => Array.from(new Set(allRepos.map((r) => r.provider))).sort(),
    [allRepos],
  );
  const statuses = useMemo(
    () => Array.from(new Set(allRepos.map((r) => r.status))).sort(),
    [allRepos],
  );

  const filteredRepos = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = allRepos.filter((repo) => {
      if (statusFilter && repo.status !== statusFilter) return false;
      if (providerFilter && repo.provider !== providerFilter) return false;
      if (q) {
        const hay = `${repo.full_name} ${repo.default_branch} ${repo.provider} ${Object.keys(repo.languages || {}).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
    return [...list].sort((a, b) => {
      if (sortBy === "name") return a.full_name.localeCompare(b.full_name);
      if (sortBy === "findings") return (b.open_findings ?? 0) - (a.open_findings ?? 0);
      if (sortBy === "size") return b.size_bytes - a.size_bytes;
      return new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime();
    });
  }, [allRepos, search, statusFilter, providerFilter, sortBy]);

  if (reposQuery.isLoading) {
    return (
      <div className="space-y-5">
        <PageHeader
          title="Repositories"
          description="Connect GitHub repositories or upload ZIP archives for safe, script-free indexing."
        />
        <SkeletonTable rows={4} />
      </div>
    );
  }

  if (reposQuery.error) {
    return <ErrorBanner error={reposQuery.error} onRetry={() => void reposQuery.refetch()} />;
  }

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFormError("");
    if (mode === "zip") uploadMutation.mutate();
    else if (mode === "github") githubMutation.mutate();
    else localMutation.mutate();
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".zip")) {
      setFormError("Only .zip archives are supported for upload.");
      return;
    }
    setFormError("");
    setZipFile(file);
  };

  const activeFilters = [
    search ? { key: "q", label: `Search: ${search}`, onRemove: () => setSearch("") } : null,
    statusFilter
      ? { key: "status", label: `Status: ${statusFilter}`, onRemove: () => setStatusFilter("") }
      : null,
    providerFilter
      ? {
          key: "provider",
          label: `Provider: ${providerFilter}`,
          onRemove: () => setProviderFilter(""),
        }
      : null,
  ].filter((x): x is NonNullable<typeof x> => Boolean(x));

  const isPending =
    uploadMutation.isPending || githubMutation.isPending || localMutation.isPending;

  const readyCount = allRepos.filter((r) => r.status === "ready" || r.status === "scanned").length;
  const indexingCount = allRepos.filter((r) => r.status === "indexing").length;
  const totalOpenFindings = allRepos.reduce((sum, r) => sum + (r.open_findings ?? 0), 0);

  return (
    <div className="space-y-5">
      <GlassPanel variant="primary" rim>
        <div className="relative z-10 p-5 sm:p-6">
          <PageHeader
            eyebrow="Repository Intelligence"
            title="Repositories"
            description="Connect GitHub repositories or upload ZIP archives for safe, script-free AST indexing, dependency mapping, and scanning."
            badge={
              <Badge tone="accent">
                <span className="tabular-nums">{allRepos.length}</span> connected
              </Badge>
            }
            actions={
              canWrite ? (
                <Button onClick={() => setModalOpen(true)}>
                  <Plus className="h-4 w-4" aria-hidden="true" />
                  <span>Add repository</span>
                </Button>
              ) : undefined
            }
          />

          {allRepos.length > 0 && (
            <div className="mt-5 grid grid-cols-2 divide-[var(--border-subtle)] border-t border-[var(--border-subtle)] pt-4 sm:grid-cols-4 sm:divide-x">
              <div className="pr-3">
                <div className="text-[11px] font-medium text-[var(--text-muted)]">Indexed &amp; Ready</div>
                <div className="tabular-nums mt-1 text-xl font-semibold text-[var(--success-text)]">
                  {readyCount}
                </div>
              </div>
              <div className="pl-3 sm:px-4">
                <div className="text-[11px] font-medium text-[var(--text-muted)]">Indexing</div>
                <div className="tabular-nums mt-1 text-xl font-semibold text-[var(--cyan-text)]">
                  {indexingCount}
                </div>
              </div>
              <div className="mt-3 pr-3 sm:mt-0 sm:px-4">
                <div className="text-[11px] font-medium text-[var(--text-muted)]">Active Findings</div>
                <div className="tabular-nums mt-1 text-xl font-semibold text-[var(--text-primary)]">
                  {totalOpenFindings}
                </div>
              </div>
              <div className="mt-3 pl-3 sm:mt-0 sm:pl-4">
                <div className="text-[11px] font-medium text-[var(--text-muted)]">Sources</div>
                <div className="tabular-nums mt-1 text-xl font-semibold text-[var(--text-primary)]">
                  {providers.length}
                </div>
              </div>
            </div>
          )}
        </div>
      </GlassPanel>

      {allRepos.length === 0 ? (
        <EmptyState
          icon={<FolderGit2 className="h-5 w-5" />}
          title="No repositories in this workspace"
          description="Upload a repository ZIP archive or connect a GitHub repository to begin code intelligence, dependency mapping, and security scanning."
          action={
            canWrite ? (
              <Button onClick={() => setModalOpen(true)}>
                <Plus className="h-4 w-4" aria-hidden="true" />
                <span>Add repository</span>
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          {/* Glass filter toolbar */}
          <Card variant="subtle" className="p-3.5">
            <div className="flex flex-wrap items-center gap-2">
              <SearchInput
                value={search}
                onChange={setSearch}
                placeholder="Filter repositories, branches, languages..."
                ariaLabel="Filter repositories"
                className="min-w-[210px] flex-1"
              />
              <Select
                aria-label="Filter by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                fullWidth={false}
                compact
                className="min-w-[132px]"
              >
                <option value="">All statuses</option>
                {statuses.map((s) => (
                  <option key={s} value={s}>
                    {s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ")}
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Filter by provider"
                value={providerFilter}
                onChange={(e) => setProviderFilter(e.target.value)}
                fullWidth={false}
                compact
                className="min-w-[132px]"
              >
                <option value="">All providers</option>
                {providers.map((p) => (
                  <option key={p} value={p}>
                    {p === "github" ? "GitHub" : p.charAt(0).toUpperCase() + p.slice(1)}
                  </option>
                ))}
              </Select>
              <Select
                aria-label="Sort repositories"
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value as SortKey)}
                fullWidth={false}
                compact
                className="min-w-[168px]"
              >
                <option value="updated">Sort: Recently updated</option>
                <option value="findings">Sort: Most findings</option>
                <option value="name">Sort: Name (A-Z)</option>
                <option value="size">Sort: Largest size</option>
              </Select>
              <div className="inline-flex rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] p-0.5">
                <button
                  type="button"
                  onClick={() => setViewMode("grid")}
                  aria-label="Grid view"
                  aria-pressed={viewMode === "grid"}
                  className={cn(
                    "cursor-pointer rounded p-1.5 transition-colors",
                    viewMode === "grid"
                      ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]"
                      : "text-[var(--text-faint)] hover:text-[var(--text-primary)]",
                  )}
                >
                  <LayoutGrid className="h-3.5 w-3.5" />
                </button>
                <button
                  type="button"
                  onClick={() => setViewMode("table")}
                  aria-label="Table view"
                  aria-pressed={viewMode === "table"}
                  className={cn(
                    "cursor-pointer rounded p-1.5 transition-colors",
                    viewMode === "table"
                      ? "bg-[var(--bg-surface)] text-[var(--text-primary)] shadow-[var(--shadow-xs)]"
                      : "text-[var(--text-faint)] hover:text-[var(--text-primary)]",
                  )}
                >
                  <List className="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
            {activeFilters.length > 0 && (
              <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] pt-2.5">
                <FilterChips
                  chips={activeFilters}
                  onClearAll={() => {
                    setSearch("");
                    setStatusFilter("");
                    setProviderFilter("");
                  }}
                />
                <span className="tabular-nums text-[11px] text-[var(--text-muted)]">
                  {filteredRepos.length} of {allRepos.length} shown
                </span>
              </div>
            )}
          </Card>

          {filteredRepos.length === 0 ? (
            <EmptyState
              compact
              icon={<FolderGit2 className="h-5 w-5" />}
              title="No matching repositories"
              description="Adjust the search term or clear active filters."
              action={
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => {
                    setSearch("");
                    setStatusFilter("");
                    setProviderFilter("");
                  }}
                >
                  Clear filters
                </Button>
              }
            />
          ) : viewMode === "grid" ? (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 2xl:grid-cols-3">
              {filteredRepos.map((repo) => (
                <Card
                  key={repo.id}
                  interactive
                  className="flex flex-col justify-between overflow-hidden"
                >
                  <div className="space-y-3.5 p-4.5">
                    <div className="flex items-start justify-between gap-2.5">
                      <div className="flex min-w-0 items-start gap-3">
                        <RepositoryEmblem provider={repo.provider} name={repo.full_name} size="md" />
                        <div className="min-w-0">
                          <Link
                            to={`/repositories/${repo.id}`}
                            className="group inline-flex max-w-full items-center gap-1 text-[14.5px] font-semibold tracking-[-0.015em] text-[var(--text-primary)] hover:text-[var(--accent-text)]"
                          >
                            <span className="truncate">{repo.full_name}</span>
                            <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-[var(--accent-text)] opacity-0 transition-opacity group-hover:opacity-100" />
                          </Link>
                          <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px] text-[var(--text-muted)]">
                            <span className="rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)]/80 px-1.5 py-0.25 font-mono text-[10px] font-medium uppercase tracking-wider text-[var(--text-secondary)]">
                              {repo.provider}
                            </span>
                            <span className="inline-flex items-center gap-1 font-mono text-[11px]">
                              <GitBranch className="h-3 w-3 text-[var(--text-faint)]" aria-hidden="true" />
                              {repo.default_branch}
                            </span>
                            {repo.last_indexed_commit && (
                              <span className="inline-flex items-center gap-1 font-mono text-[var(--cyan-text)]">
                                <GitCommit className="h-3 w-3" aria-hidden="true" />
                                {shortSha(repo.last_indexed_commit, 7)}
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                      <StatusBadge status={repo.status} />
                    </div>

                    {repo.active_job && (
                      <div className="space-y-1.5 rounded-[10px] border border-[var(--cyan-border)] bg-[var(--cyan-subtle)] px-3 py-2.5 text-[11px]">
                        <div className="flex items-center justify-between gap-2">
                          <span className="truncate font-medium text-[var(--cyan-text)]">
                            {repo.active_job.message || repo.active_job.type.replace(/_/g, " ")}
                          </span>
                          <span className="tabular-nums font-mono font-semibold text-[var(--cyan-text)]">
                            {repo.active_job.progress}%
                          </span>
                        </div>
                        <ScanPipelineBar status={repo.active_job.status} progress={repo.active_job.progress} compact />
                      </div>
                    )}

                    {repo.error && (
                      <p className="rounded-[10px] border border-[var(--danger-border)] bg-[var(--danger-subtle)] px-3 py-2 text-[11px] leading-relaxed text-[var(--danger-text)]">
                        {repo.error}
                      </p>
                    )}

                    <LanguageBar languages={repo.languages} />
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border-subtle)] bg-[var(--bg-inset)]/60 px-4.5 py-2.5 text-[11px]">
                    <FindingCountsPills repo={repo} />
                    <div className="flex items-center gap-2 text-[var(--text-faint)]">
                      <span className="tabular-nums font-mono">{formatBytes(repo.size_bytes)}</span>
                      <span aria-hidden="true">&middot;</span>
                      <span title="Last scan">
                        {repo.last_scanned_at
                          ? `Scanned ${formatRelativeTime(repo.last_scanned_at)}`
                          : "Not scanned"}
                      </span>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          ) : (
            <Card className="overflow-x-auto">
              <table className="w-full min-w-[680px] text-left text-xs">
                <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
                  <tr>
                    <th className="px-4 py-2.5">Repository</th>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5">Branch / Commit</th>
                    <th className="px-4 py-2.5">Size</th>
                    <th className="px-4 py-2.5">Active Findings</th>
                    <th className="px-4 py-2.5 text-right">Last Scan</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border-subtle)]">
                  {filteredRepos.map((repo) => (
                    <tr
                      key={repo.id}
                      className="transition-colors hover:bg-[var(--bg-subtle)]/50"
                    >
                      <td className="px-4 py-3">
                        <Link
                          to={`/repositories/${repo.id}`}
                          className="font-semibold text-[var(--text-primary)] hover:text-[var(--accent-text)] hover:underline"
                        >
                          {repo.full_name}
                        </Link>
                        <div className="mt-0.5 text-[11px] uppercase tracking-wider text-[var(--text-faint)]">
                          {repo.provider}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge status={repo.status} />
                      </td>
                      <td className="px-4 py-3">
                        <div className="inline-flex items-center gap-1.5 text-[var(--text-secondary)]">
                          <GitBranch className="h-3 w-3 text-[var(--text-faint)]" />
                          <span>{repo.default_branch}</span>
                        </div>
                        {repo.last_indexed_commit && (
                          <div className="font-mono text-[11px] text-[var(--cyan-text)]">
                            {shortSha(repo.last_indexed_commit, 8)}
                          </div>
                        )}
                      </td>
                      <td className="tabular-nums px-4 py-3 text-[var(--text-muted)]">
                        {formatBytes(repo.size_bytes)}
                      </td>
                      <td className="px-4 py-3">
                        <FindingCountsPills repo={repo} />
                      </td>
                      <td className="px-4 py-3 text-right text-[var(--text-muted)]">
                        {repo.last_scanned_at ? formatRelativeTime(repo.last_scanned_at) : "Never"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}
        </>
      )}

      {/* Add Repository Modal */}
      <Modal
        open={modalOpen}
        onClose={() => {
          setModalOpen(false);
          setFormError("");
        }}
        title="Add Repository"
        description="Safe, script-free ingestion — Repozen never executes build scripts, hooks, or lifecycle commands."
      >
        <div
          role="tablist"
          aria-label="Repository source"
          className="rz-glass-subtle mb-4 grid grid-cols-3 gap-1 rounded-[11px] p-1"
        >
          {(
            [
              ["zip", "ZIP Archive", Upload],
              ["github", "GitHub", FolderGit2],
              ["local", "Local (Dev)", HardDrive],
            ] as const
          ).map(([id, label, Icon]) => {
            const active = mode === id;
            return (
              <button
                key={id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setMode(id);
                  setFormError("");
                }}
                className={cn(
                  "flex cursor-pointer items-center justify-center gap-1.5 rounded-[8px] px-2 py-1.5 text-xs font-medium transition-all",
                  active
                    ? "rz-nav-active text-[var(--text-primary)]"
                    : "border border-transparent text-[var(--text-muted)] hover:text-[var(--text-primary)]",
                )}
              >
                <Icon className={cn("h-3.5 w-3.5", active && "text-[var(--accent-text)]")} aria-hidden="true" />
                <span>{label}</span>
              </button>
            );
          })}
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          {formError && (
            <div
              className="rounded-md border border-[var(--danger-border)] bg-[var(--danger-subtle)] px-3 py-2 text-xs text-[var(--danger-text)]"
              role="alert"
            >
              {formError}
            </div>
          )}

          {mode === "zip" && (
            <>
              <div className="space-y-1.5">
                <label
                  htmlFor="repo-zip-upload"
                  className="block text-xs font-medium text-[var(--text-secondary)]"
                >
                  ZIP Archive (.zip) <span className="text-[var(--danger-text)]">*</span>
                </label>
                <div
                  onDragOver={(e) => {
                    e.preventDefault();
                    setDragActive(true);
                  }}
                  onDragLeave={() => setDragActive(false)}
                  onDrop={handleDrop}
                  className={cn(
                    "relative flex flex-col items-center justify-center rounded-[12px] border border-dashed px-4 py-7 text-center transition-all",
                    dragActive
                      ? "border-[var(--accent-bright)] bg-[var(--accent-subtle)]"
                      : "border-[var(--border-strong)] bg-[var(--bg-inset)]/80 hover:border-[var(--accent-border)]",
                  )}
                >
                  <input
                    ref={fileInputRef}
                    id="repo-zip-upload"
                    type="file"
                    accept=".zip,application/zip"
                    required={!zipFile}
                    onChange={(e) => {
                      const file = e.target.files?.[0] || null;
                      setZipFile(file);
                      setFormError("");
                    }}
                    className="sr-only"
                  />
                  {zipFile ? (
                    <div className="flex items-center gap-2.5">
                      <FileArchive className="h-5 w-5 text-[var(--accent-text)]" />
                      <div className="text-left">
                        <p className="text-xs font-semibold text-[var(--text-primary)]">
                          {zipFile.name}
                        </p>
                        <p className="tabular-nums text-[11px] text-[var(--text-muted)]">
                          {formatBytes(zipFile.size)}
                        </p>
                      </div>
                      <button
                        type="button"
                        onClick={() => {
                          setZipFile(null);
                          if (fileInputRef.current) fileInputRef.current.value = "";
                        }}
                        aria-label="Remove selected archive"
                        className="ml-2 rounded p-1 text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                      >
                        <X className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  ) : (
                    <>
                      <Upload className="mb-2 h-5 w-5 text-[var(--text-muted)]" />
                      <p className="text-xs text-[var(--text-secondary)]">
                        Drag &amp; drop a <code className="font-mono text-[11px]">.zip</code>{" "}
                        archive here, or{" "}
                        <button
                          type="button"
                          onClick={() => fileInputRef.current?.click()}
                          className="cursor-pointer font-semibold text-[var(--accent-text)] hover:underline"
                        >
                          browse files
                        </button>
                      </p>
                      <p className="mt-1 text-[11px] text-[var(--text-faint)]">
                        Validated against path traversal, symlinks, and zip bombs.
                      </p>
                    </>
                  )}
                </div>
              </div>

              <FormField
                label="Display name (optional)"
                htmlFor="repo-display-name"
                hint="Defaults to the uploaded archive filename if left blank."
              >
                <Input
                  id="repo-display-name"
                  value={repoName}
                  onChange={(e) => setRepoName(e.target.value)}
                  placeholder="my-service"
                />
              </FormField>
            </>
          )}

          {mode === "github" && (
            <>
              <FormField
                label="Repository (owner/name)"
                htmlFor="gh-repo-name"
                required
                hint="Fetched via tarball API — configure a read-only GitHub token in Settings for private repos."
              >
                <Input
                  id="gh-repo-name"
                  required
                  value={ghFullName}
                  onChange={(e) => setGhFullName(e.target.value)}
                  placeholder="octocat/hello-world"
                />
              </FormField>
              <FormField label="Branch (optional)" htmlFor="gh-branch">
                <Input
                  id="gh-branch"
                  value={ghBranch}
                  onChange={(e) => setGhBranch(e.target.value)}
                  placeholder="main"
                />
              </FormField>
            </>
          )}

          {mode === "local" && (
            <>
              <FormField
                label="Absolute local directory path"
                htmlFor="local-repo-path"
                required
                hint="Available only when REPOZEN_ALLOW_LOCAL_PATHS=true in development."
              >
                <Input
                  id="local-repo-path"
                  required
                  value={localPath}
                  onChange={(e) => setLocalPath(e.target.value)}
                  placeholder="/path/to/project"
                  className="font-mono text-xs"
                />
              </FormField>
              <FormField label="Display name (optional)" htmlFor="local-display-name">
                <Input
                  id="local-display-name"
                  value={repoName}
                  onChange={(e) => setRepoName(e.target.value)}
                  placeholder="my-local-repo"
                />
              </FormField>
            </>
          )}

          <div className="flex justify-end gap-2 border-t border-[var(--border-subtle)] pt-4">
            <Button type="button" variant="secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={isPending}>
              {isPending ? "Connecting..." : "Connect & Index"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
