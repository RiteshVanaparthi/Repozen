import React, { useState } from "react";
import { Link } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderGit2, GitBranch, HardDrive, Plus, Upload } from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { Repository } from "../types/api";
import {
  Button,
  Card,
  EmptyState,
  ErrorBanner,
  LoadingBlock,
  Modal,
} from "../components/ui";
import { formatBytes, formatDate } from "../lib/utils";

export function RepositoriesPage() {
  const { activeWorkspace, canWrite } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [mode, setMode] = useState<"zip" | "github" | "local">("zip");
  const [zipFile, setZipFile] = useState<File | null>(null);
  const [repoName, setRepoName] = useState("");
  const [ghFullName, setGhFullName] = useState("");
  const [ghBranch, setGhBranch] = useState("");
  const [localPath, setLocalPath] = useState("");
  const [formError, setFormError] = useState("");

  const reposQuery = useQuery<{ items: Repository[] }>({
    queryKey: ["repositories", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/repositories`),
    enabled: Boolean(wsId),
    refetchInterval: (query) => {
      const items = query.state.data?.items || [];
      return items.some((r) => r.status === "indexing") ? 2000 : false;
    },
  });

  const uploadMutation = useMutation({
    mutationFn: async () => {
      if (!zipFile) throw new Error("Choose a .zip archive first");
      const form = new FormData();
      form.append("file", zipFile);
      if (repoName) form.append("name", repoName);
      return apiFetch(`/workspaces/${wsId}/repositories/upload`, {
        method: "POST",
        body: form,
      });
    },
    onSuccess: () => {
      setModalOpen(false);
      setZipFile(null);
      setRepoName("");
      setFormError("");
      queryClient.invalidateQueries({ queryKey: ["repositories", wsId] });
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
      setGhFullName("");
      setGhBranch("");
      setFormError("");
      queryClient.invalidateQueries({ queryKey: ["repositories", wsId] });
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
      setLocalPath("");
      setRepoName("");
      setFormError("");
      queryClient.invalidateQueries({ queryKey: ["repositories", wsId] });
    },
    onError: (err: unknown) =>
      setFormError(err instanceof Error ? err.message : "Local connect failed"),
  });

  if (reposQuery.isLoading) return <LoadingBlock label="Loading repositories..." />;
  if (reposQuery.error) {
    return <ErrorBanner error={reposQuery.error} onRetry={() => reposQuery.refetch()} />;
  }

  const repos = reposQuery.data?.items || [];

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setFormError("");
    if (mode === "zip") uploadMutation.mutate();
    else if (mode === "github") githubMutation.mutate();
    else localMutation.mutate();
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">Repositories</h1>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Connect GitHub repositories or upload ZIP archives for safe, script-free indexing.
          </p>
        </div>
        {canWrite && (
          <Button onClick={() => setModalOpen(true)}>
            <Plus className="h-4 w-4" />
            <span>Add repository</span>
          </Button>
        )}
      </div>

      {repos.length === 0 ? (
        <EmptyState
          icon={<FolderGit2 className="h-8 w-8" />}
          title="No repositories in this workspace"
          description="Upload a repository ZIP archive or connect a GitHub repository to begin code intelligence and security scanning."
          action={
            canWrite ? (
              <Button onClick={() => setModalOpen(true)}>Add repository</Button>
            ) : undefined
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {repos.map((repo) => {
            const topLangs = Object.entries(repo.languages || {}).slice(0, 3);
            return (
              <Card key={repo.id} className="flex flex-col justify-between p-4">
                <div>
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <Link
                        to={`/repositories/${repo.id}`}
                        className="text-base font-semibold text-indigo-600 hover:underline dark:text-indigo-400"
                      >
                        {repo.full_name}
                      </Link>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-slate-500">
                        <span className="uppercase">{repo.provider}</span>
                        <span>&middot;</span>
                        <span className="inline-flex items-center gap-1">
                          <GitBranch className="h-3 w-3" /> {repo.default_branch}
                        </span>
                        <span>&middot;</span>
                        <span>{formatBytes(repo.size_bytes)}</span>
                      </div>
                    </div>
                    <span
                      className={
                        repo.status === "ready"
                          ? "rounded bg-emerald-500/15 px-2 py-0.5 text-xs font-medium text-emerald-500"
                          : repo.status === "error"
                            ? "rounded bg-rose-500/15 px-2 py-0.5 text-xs font-medium text-rose-500"
                            : "rounded bg-amber-500/15 px-2 py-0.5 text-xs font-medium text-amber-500"
                      }
                    >
                      {repo.status}
                    </span>
                  </div>
                  {repo.error && (
                    <p className="mt-2 rounded bg-rose-500/10 p-2 text-xs text-rose-500">
                      {repo.error}
                    </p>
                  )}
                  {topLangs.length > 0 && (
                    <div className="mt-3 flex flex-wrap gap-1.5">
                      {topLangs.map(([lang, info]) => (
                        <span
                          key={lang}
                          className="rounded border border-slate-200 px-2 py-0.5 text-[11px] dark:border-slate-700"
                        >
                          {lang} {info.percent}%
                        </span>
                      ))}
                    </div>
                  )}
                </div>
                <div className="mt-4 flex items-center justify-between border-t border-slate-200 pt-3 text-xs text-slate-500 dark:border-slate-800">
                  <span>
                    Active findings:{" "}
                    <strong className="text-slate-900 dark:text-slate-100">
                      {repo.open_findings ?? 0}
                    </strong>
                  </span>
                  <span>Last scan: {formatDate(repo.last_scanned_at)}</span>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      <Modal open={modalOpen} onClose={() => setModalOpen(false)} title="Add Repository">
        <div className="mb-4 flex gap-1 rounded-md border border-slate-200 p-1 dark:border-slate-800">
          {(
            [
              ["zip", "ZIP Archive", Upload],
              ["github", "GitHub", FolderGit2],
              ["local", "Local (Dev)", HardDrive],
            ] as const
          ).map(([id, label, Icon]) => (
            <button
              key={id}
              type="button"
              onClick={() => {
                setMode(id);
                setFormError("");
              }}
              className={`flex flex-1 items-center justify-center gap-1.5 rounded px-2 py-1.5 text-xs font-medium ${
                mode === id
                  ? "bg-indigo-600 text-white"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              <span>{label}</span>
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="space-y-3">
          {formError && (
            <div className="rounded border border-rose-500/30 bg-rose-500/10 p-2.5 text-xs text-rose-500">
              {formError}
            </div>
          )}

          {mode === "zip" && (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium">ZIP Archive (.zip)</label>
                <input
                  type="file"
                  accept=".zip,application/zip"
                  required
                  onChange={(e) => setZipFile(e.target.files?.[0] || null)}
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-950"
                />
                <p className="mt-1 text-[11px] text-slate-500">
                  Archives are extracted safely with symlink, traversal, and zip-bomb validation.
                </p>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Display name (optional)</label>
                <input
                  value={repoName}
                  onChange={(e) => setRepoName(e.target.value)}
                  placeholder="my-service"
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
            </>
          )}

          {mode === "github" && (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium">Repository (owner/name)</label>
                <input
                  required
                  value={ghFullName}
                  onChange={(e) => setGhFullName(e.target.value)}
                  placeholder="octocat/hello-world"
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Branch (optional)</label>
                <input
                  value={ghBranch}
                  onChange={(e) => setGhBranch(e.target.value)}
                  placeholder="main"
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
            </>
          )}

          {mode === "local" && (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium">Absolute local directory path</label>
                <input
                  required
                  value={localPath}
                  onChange={(e) => setLocalPath(e.target.value)}
                  placeholder="/path/to/project"
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-950"
                />
                <p className="mt-1 text-[11px] text-slate-500">
                  Available only when REPOZEN_ALLOW_LOCAL_PATHS=true in development.
                </p>
              </div>
              <div>
                <label className="mb-1 block text-xs font-medium">Display name (optional)</label>
                <input
                  value={repoName}
                  onChange={(e) => setRepoName(e.target.value)}
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
            </>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button
              type="submit"
              disabled={
                uploadMutation.isPending || githubMutation.isPending || localMutation.isPending
              }
            >
              Connect &amp; Index
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
