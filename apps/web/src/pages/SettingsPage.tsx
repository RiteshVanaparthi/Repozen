import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { KeyRound, Shield, Users } from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type {
  AIConfig,
  AuditLogItem,
  AuthSessionItem,
  GitHubIntegrationStatus,
  InvitationItem,
  NotificationPreferences,
  Role,
  Severity,
  WorkspaceMemberItem,
} from "../types/api";
import {
  Button,
  Card,
  ErrorBanner,
  LoadingBlock,
  PermissionDeniedBanner,
} from "../components/ui";
import { formatDate } from "../lib/utils";

type SettingsTab = "general" | "members" | "github" | "ai" | "audit" | "notifications" | "account";

export function SettingsPage() {
  const { activeWorkspace, canManage, refreshAuth } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();
  const [tab, setTab] = useState<SettingsTab>("general");
  const [notice, setNotice] = useState("");
  const [errMsg, setErrMsg] = useState("");

  // General + scanner settings
  const [wsName, setWsName] = useState(activeWorkspace?.name || "");
  const [depScan, setDepScan] = useState(true);
  const [secScan, setSecScan] = useState(true);
  const [sastScan, setSastScan] = useState(true);
  const [allowExtAi, setAllowExtAi] = useState(false);

  // Members & invitations
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"admin" | "developer" | "viewer">("developer");
  const [lastInviteUrl, setLastInviteUrl] = useState("");

  // GitHub
  const [ghToken, setGhToken] = useState("");
  const [ghWebhookSecret, setGhWebhookSecret] = useState("");
  const [ghAutoScan, setGhAutoScan] = useState(true);
  const [ghPrSummary, setGhPrSummary] = useState(false);
  const [newWebhookInfo, setNewWebhookInfo] = useState<{ url?: string; secret?: string }>({});

  // AI
  const [aiProvider, setAiProvider] = useState<"disabled" | "ollama" | "openai_compatible">("disabled");
  const [aiUrl, setAiUrl] = useState("http://localhost:11434");
  const [aiModel, setAiModel] = useState("llama3.1");
  const [aiKey, setAiKey] = useState("");
  const [aiExtEnabled, setAiExtEnabled] = useState(false);
  const [aiDisclosure, setAiDisclosure] = useState(false);

  // Account
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");

  // Personal notification preferences
  const [notificationSeverity, setNotificationSeverity] = useState<Severity>("high");
  const [emailNotifications, setEmailNotifications] = useState(false);

  const wsQuery = useQuery<{
    name: string;
    settings: {
      scanners?: { dependency?: boolean; secret?: boolean; sast?: boolean };
      allow_external_ai?: boolean;
    };
  }>({
    queryKey: ["workspace", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}`),
    enabled: Boolean(wsId),
  });

  useEffect(() => {
    if (wsQuery.data) {
      setWsName(wsQuery.data.name);
      const sc = wsQuery.data.settings?.scanners || {};
      setDepScan(sc.dependency ?? true);
      setSecScan(sc.secret ?? true);
      setSastScan(sc.sast ?? true);
      setAllowExtAi(Boolean(wsQuery.data.settings?.allow_external_ai));
    }
  }, [wsQuery.data]);

  const membersQuery = useQuery<WorkspaceMemberItem[]>({
    queryKey: ["members", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/members`),
    enabled: Boolean(wsId) && tab === "members",
  });

  const invitesQuery = useQuery<InvitationItem[]>({
    queryKey: ["invitations", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/invitations`),
    enabled: Boolean(wsId) && tab === "members" && canManage,
  });

  const ghQuery = useQuery<GitHubIntegrationStatus>({
    queryKey: ["integrations", "github", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/integrations/github`),
    enabled: Boolean(wsId) && tab === "github",
  });

  useEffect(() => {
    if (ghQuery.data?.connected) {
      setGhAutoScan(Boolean(ghQuery.data.auto_scan));
      setGhPrSummary(Boolean(ghQuery.data.post_pr_summary));
    }
  }, [ghQuery.data]);

  const aiQuery = useQuery<AIConfig>({
    queryKey: ["ai", "config", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/ai/config`),
    enabled: Boolean(wsId) && tab === "ai",
  });

  useEffect(() => {
    if (aiQuery.data) {
      setAiProvider(aiQuery.data.provider);
      setAiUrl(aiQuery.data.base_url || "http://localhost:11434");
      setAiModel(aiQuery.data.model || "llama3.1");
      setAiExtEnabled(Boolean(aiQuery.data.external_enabled));
      setAiDisclosure(Boolean(aiQuery.data.disclosure_acknowledged));
    }
  }, [aiQuery.data]);

  const auditQuery = useQuery<{ items: AuditLogItem[] }>({
    queryKey: ["audit", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}/audit-logs?page_size=50`),
    enabled: Boolean(wsId) && tab === "audit" && canManage,
  });

  const sessionsQuery = useQuery<{ items: AuthSessionItem[] }>({
    queryKey: ["auth", "sessions"],
    queryFn: () => apiFetch("/auth/sessions"),
    enabled: tab === "account",
  });

  const notificationPreferencesQuery = useQuery<NotificationPreferences>({
    queryKey: ["notifications", "settings"],
    queryFn: () => apiFetch("/notifications/settings"),
    enabled: tab === "notifications",
  });

  useEffect(() => {
    if (notificationPreferencesQuery.data) {
      setNotificationSeverity(notificationPreferencesQuery.data.notify_severity);
      setEmailNotifications(notificationPreferencesQuery.data.email_enabled);
    }
  }, [notificationPreferencesQuery.data]);

  const saveGeneral = useMutation({
    mutationFn: async () => {
      await apiFetch(`/workspaces/${wsId}`, {
        method: "PATCH",
        body: JSON.stringify({ name: wsName }),
      });
      await apiFetch(`/workspaces/${wsId}/settings`, {
        method: "PATCH",
        body: JSON.stringify({
          scanners: { dependency: depScan, secret: secScan, sast: sastScan },
          allow_external_ai: allowExtAi,
        }),
      });
    },
    onSuccess: async () => {
      setErrMsg("");
      setNotice("Workspace settings updated.");
      await refreshAuth();
      queryClient.invalidateQueries({ queryKey: ["workspace", wsId] });
      queryClient.invalidateQueries({ queryKey: ["ai", "config", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Failed to save"),
  });

  const inviteMutation = useMutation({
    mutationFn: () =>
      apiFetch<InvitationItem>(`/workspaces/${wsId}/invitations`, {
        method: "POST",
        body: JSON.stringify({ email: inviteEmail, role: inviteRole }),
      }),
    onSuccess: (inv) => {
      setErrMsg("");
      if (inv.email_delivery !== "failed") setInviteEmail("");
      setLastInviteUrl(inv.invite_url || "");
      setNotice(
        inv.email_delivery === "failed"
          ? `Invitation email to ${inv.email} could not be delivered. You can try again.`
          : inv.email_delivery === "queued"
            ? `Invitation email queued for ${inv.email}. Delivery will retry automatically if needed.`
            : inv.email_delivery === "sent"
            ? `Invitation email sent to ${inv.email}.`
            : `Invitation created for ${inv.email}.`,
      );
      queryClient.invalidateQueries({ queryKey: ["invitations", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Failed to invite"),
  });

  const roleMutation = useMutation({
    mutationFn: ({ memberId, role }: { memberId: string; role: Role }) =>
      apiFetch(`/workspaces/${wsId}/members/${memberId}`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["members", wsId] }),
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Role change failed"),
  });

  const connectGh = useMutation({
    mutationFn: () =>
      apiFetch<GitHubIntegrationStatus>(`/workspaces/${wsId}/integrations/github`, {
        method: "POST",
        body: JSON.stringify({
          token: ghToken,
          webhook_secret: ghWebhookSecret || undefined,
          auto_scan: ghAutoScan,
          post_pr_summary: ghPrSummary,
        }),
      }),
    onSuccess: (res) => {
      setErrMsg("");
      setGhToken("");
      setNewWebhookInfo({ url: res.webhook_url, secret: res.webhook_secret });
      setNotice("GitHub integration connected.");
      queryClient.invalidateQueries({ queryKey: ["integrations", "github", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "GitHub connect failed"),
  });

  const updateGh = useMutation({
    mutationFn: () =>
      apiFetch<GitHubIntegrationStatus>(`/workspaces/${wsId}/integrations/github`, {
        method: "PATCH",
        body: JSON.stringify({ auto_scan: ghAutoScan, post_pr_summary: ghPrSummary }),
      }),
    onSuccess: () => {
      setErrMsg("");
      setNotice("GitHub integration preferences saved.");
      queryClient.invalidateQueries({ queryKey: ["integrations", "github", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "GitHub update failed"),
  });

  const disconnectGh = useMutation({
    mutationFn: () => apiFetch(`/workspaces/${wsId}/integrations/github`, { method: "DELETE" }),
    onSuccess: () => {
      setNotice("GitHub integration disconnected.");
      queryClient.invalidateQueries({ queryKey: ["integrations", "github", wsId] });
    },
  });

  const saveAi = useMutation({
    mutationFn: () =>
      apiFetch<AIConfig>(`/workspaces/${wsId}/ai/config`, {
        method: "PUT",
        body: JSON.stringify({
          provider: aiProvider,
          base_url: aiProvider === "disabled" ? undefined : aiUrl,
          model: aiProvider === "disabled" ? undefined : aiModel,
          api_key: aiKey || undefined,
          external_enabled: aiProvider === "openai_compatible" ? aiExtEnabled : false,
          disclosure_ack: aiProvider === "openai_compatible" ? aiDisclosure : false,
        }),
      }),
    onSuccess: () => {
      setErrMsg("");
      setAiKey("");
      setNotice("AI provider configuration saved.");
      queryClient.invalidateQueries({ queryKey: ["ai", "config", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "AI config failed"),
  });

  const changePassword = useMutation({
    mutationFn: () =>
      apiFetch("/auth/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: curPw, new_password: newPw }),
      }),
    onSuccess: () => {
      setCurPw("");
      setNewPw("");
      setErrMsg("");
      setNotice("Password updated and other sessions revoked.");
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Password change failed"),
  });

  const saveNotificationPreferences = useMutation({
    mutationFn: () =>
      apiFetch<NotificationPreferences>("/notifications/settings", {
        method: "PUT",
        body: JSON.stringify({
          notify_severity: notificationSeverity,
          email_enabled: emailNotifications,
        }),
      }),
    onSuccess: (preferences) => {
      setErrMsg("");
      setNotice("Notification preferences saved.");
      queryClient.setQueryData(["notifications", "settings"], preferences);
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Failed to save preferences"),
  });

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-xl font-bold tracking-tight">Workspace &amp; Account Settings</h1>
        <p className="text-xs text-slate-600 dark:text-slate-400">
          Manage scanners, members, GitHub integration, AI privacy policy, and audit history.
        </p>
      </div>

      <div className="flex flex-wrap gap-1 border-b border-slate-200 dark:border-slate-800">
        {(
          [
            ["general", "General & Scanners"],
            ["members", "Members & Invites"],
            ["github", "GitHub Integration"],
            ["ai", "AI & Privacy"],
            ["audit", "Audit Logs"],
            ["notifications", "Notifications"],
            ["account", "Account & Sessions"],
          ] as [SettingsTab, string][]
        ).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => {
              setTab(key);
              setNotice("");
              setErrMsg("");
            }}
            className={`border-b-2 px-3 py-2 text-xs font-semibold ${
              tab === key
                ? "border-indigo-600 text-indigo-600 dark:border-indigo-400 dark:text-indigo-300"
                : "border-transparent text-slate-600 hover:text-slate-900 dark:text-slate-400"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {notice && (
        <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-600 dark:text-emerald-300">
          {notice}
        </div>
      )}
      {errMsg && <ErrorBanner error={new Error(errMsg)} />}

      {tab === "general" && (
        <Card className="max-w-xl p-5 space-y-4 text-xs">
          {!canManage && <PermissionDeniedBanner message="Admin role or higher required to edit workspace settings." />}
          <div>
            <label className="mb-1 block font-medium">Workspace name</label>
            <input
              disabled={!canManage}
              value={wsName}
              onChange={(e) => setWsName(e.target.value)}
              className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </div>
          <div className="space-y-2">
            <div className="font-medium">Enabled Scanners</div>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                disabled={!canManage}
                checked={depScan}
                onChange={(e) => setDepScan(e.target.checked)}
              />
              <span>Dependency inventory &amp; OSV vulnerability checks</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                disabled={!canManage}
                checked={secScan}
                onChange={(e) => setSecScan(e.target.checked)}
              />
              <span>Secret detection (Gitleaks / built-in fallback)</span>
            </label>
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                disabled={!canManage}
                checked={sastScan}
                onChange={(e) => setSastScan(e.target.checked)}
              />
              <span>Static analysis (Semgrep / built-in fallback)</span>
            </label>
          </div>
          <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                disabled={!canManage}
                checked={allowExtAi}
                onChange={(e) => setAllowExtAi(e.target.checked)}
              />
              <span>
                Allow external AI providers in this workspace (off by default; requires per-provider disclosure)
              </span>
            </label>
          </div>
          {canManage && (
            <Button onClick={() => saveGeneral.mutate()} disabled={saveGeneral.isPending}>
              Save settings
            </Button>
          )}
        </Card>
      )}

      {tab === "members" && (
        <div className="space-y-4">
          <Card className="p-4 space-y-3 text-xs">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold">
              <Users className="h-4 w-4" />
              <span>Workspace Members</span>
            </h2>
            {membersQuery.isLoading ? (
              <LoadingBlock label="Loading members..." />
            ) : (
              <table className="w-full text-left">
                <thead className="border-b border-slate-200 dark:border-slate-800">
                  <tr>
                    <th className="py-2">User</th>
                    <th className="py-2">Role</th>
                    <th className="py-2">Joined</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                  {(membersQuery.data || []).map((m) => (
                    <tr key={m.id}>
                      <td className="py-2">
                        <div className="font-medium">{m.name || m.email}</div>
                        <div className="text-[11px] text-slate-500">{m.email}</div>
                      </td>
                      <td className="py-2">
                        {canManage ? (
                          <select
                            value={m.role}
                            onChange={(e) =>
                              roleMutation.mutate({ memberId: m.id, role: e.target.value as Role })
                            }
                            className="rounded border border-slate-300 bg-white px-2 py-1 dark:border-slate-700 dark:bg-slate-950"
                          >
                            <option value="owner">owner</option>
                            <option value="admin">admin</option>
                            <option value="developer">developer</option>
                            <option value="viewer">viewer</option>
                          </select>
                        ) : (
                          m.role
                        )}
                      </td>
                      <td className="py-2 text-slate-500">{formatDate(m.created_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>

          {canManage && (
            <Card className="p-4 space-y-3 text-xs">
              <h2 className="text-sm font-semibold">Invite Member</h2>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  inviteMutation.mutate();
                }}
                className="flex flex-wrap gap-2"
              >
                <input
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="teammate@company.com"
                  className="flex-1 rounded border border-slate-300 bg-white px-3 py-1.5 dark:border-slate-700 dark:bg-slate-950"
                />
                <select
                  value={inviteRole}
                  onChange={(e) =>
                    setInviteRole(e.target.value as "admin" | "developer" | "viewer")
                  }
                  className="rounded border border-slate-300 bg-white px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-950"
                >
                  <option value="viewer">Viewer</option>
                  <option value="developer">Developer</option>
                  <option value="admin">Admin</option>
                </select>
                <Button type="submit" size="sm" disabled={inviteMutation.isPending}>
                  Send invite
                </Button>
              </form>
              {lastInviteUrl && (
                <div className="rounded border border-indigo-500/30 bg-indigo-500/5 p-2 font-mono text-[11px] break-all">
                  Dev invite link: {lastInviteUrl}
                </div>
              )}
              {(invitesQuery.data || []).length > 0 && (
                <div className="pt-2">
                  <div className="mb-1 font-medium text-slate-500">Pending &amp; Past Invitations</div>
                  <ul className="space-y-1">
                    {invitesQuery.data!.map((inv) => (
                      <li key={inv.id} className="flex justify-between">
                        <span>
                          {inv.email} ({inv.role})
                        </span>
                        <span className="text-right text-slate-500">
                          <span className="block">
                            {inv.accepted_at ? "Accepted" : `Expires ${formatDate(inv.expires_at)}`}
                          </span>
                          {inv.email_delivery && (
                            <span className="block">Email {inv.email_delivery}</span>
                          )}
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </Card>
          )}
        </div>
      )}

      {tab === "github" && (
        <Card className="max-w-xl p-5 space-y-4 text-xs">
          {!canManage && <PermissionDeniedBanner message="Admin role required to configure GitHub integration." />}
          {ghQuery.data?.connected ? (
            <div className="space-y-3">
              <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-3">
                Connected as <strong>{ghQuery.data.external_account || "GitHub"}</strong>
              </div>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  disabled={!canManage}
                  checked={ghAutoScan}
                  onChange={(e) => setGhAutoScan(e.target.checked)}
                />
                <span>Automatically scan on push &amp; pull request webhooks</span>
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  disabled={!canManage}
                  checked={ghPrSummary}
                  onChange={(e) => setGhPrSummary(e.target.checked)}
                />
                <span>Post redacted scan summary comment to pull requests (opt-in)</span>
              </label>
              {newWebhookInfo.url && (
                <div className="rounded border border-slate-200 p-2 font-mono text-[11px] dark:border-slate-800 space-y-1">
                  <div>Webhook URL: {newWebhookInfo.url}</div>
                  {newWebhookInfo.secret && <div>Webhook Secret (shown once): {newWebhookInfo.secret}</div>}
                </div>
              )}
              {canManage && (
                <div className="flex gap-2">
                  <Button size="sm" onClick={() => updateGh.mutate()}>
                    Save GitHub preferences
                  </Button>
                  <Button size="sm" variant="danger" onClick={() => disconnectGh.mutate()}>
                    Disconnect
                  </Button>
                </div>
              )}
            </div>
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                connectGh.mutate();
              }}
              className="space-y-3"
            >
              <div>
                <label className="mb-1 block font-medium">GitHub Personal Access Token (read-only repo scope recommended)</label>
                <input
                  type="password"
                  required
                  disabled={!canManage}
                  value={ghToken}
                  onChange={(e) => setGhToken(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium">Webhook secret (optional; auto-generated if empty)</label>
                <input
                  type="password"
                  disabled={!canManage}
                  value={ghWebhookSecret}
                  onChange={(e) => setGhWebhookSecret(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={ghAutoScan} onChange={(e) => setGhAutoScan(e.target.checked)} />
                <span>Enable automatic scans on webhook events</span>
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={ghPrSummary} onChange={(e) => setGhPrSummary(e.target.checked)} />
                <span>Post summary comment on pull requests</span>
              </label>
              {canManage && (
                <Button type="submit" disabled={connectGh.isPending}>
                  Connect GitHub
                </Button>
              )}
            </form>
          )}
        </Card>
      )}

      {tab === "ai" && (
        <Card className="max-w-xl p-5 space-y-4 text-xs">
          {!canManage && <PermissionDeniedBanner message="Admin role required to configure AI providers." />}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              saveAi.mutate();
            }}
            className="space-y-3"
          >
            <div>
              <label className="mb-1 block font-medium">AI Provider Mode</label>
              <select
                disabled={!canManage}
                value={aiProvider}
                onChange={(e) =>
                  setAiProvider(e.target.value as "disabled" | "ollama" | "openai_compatible")
                }
                className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
              >
                <option value="disabled">Disabled (core search/scanning fully functional)</option>
                <option value="ollama">Local Ollama</option>
                <option value="openai_compatible">External OpenAI-Compatible (opt-in)</option>
              </select>
            </div>
            {aiProvider !== "disabled" && (
              <>
                <div>
                  <label className="mb-1 block font-medium">
                    {aiProvider === "ollama" ? "Base URL (managed by deployment)" : "Base URL"}
                  </label>
                  <input
                    required
                    disabled={!canManage || aiProvider === "ollama"}
                    value={aiUrl}
                    onChange={(e) => setAiUrl(e.target.value)}
                    placeholder={
                      aiProvider === "ollama" ? "http://localhost:11434" : "https://api.openai.com/v1"
                    }
                    className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                  />
                  {aiProvider === "ollama" && (
                    <p className="mt-1 text-slate-500">
                      Configure the Ollama endpoint with REPOZEN_OLLAMA_BASE_URL on the Repozen
                      server.
                    </p>
                  )}
                </div>
                <div>
                  <label className="mb-1 block font-medium">Model</label>
                  <input
                    required
                    disabled={!canManage}
                    value={aiModel}
                    onChange={(e) => setAiModel(e.target.value)}
                    className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                  />
                </div>
              </>
            )}
            {aiProvider === "openai_compatible" && (
              <>
                <div>
                  <label className="mb-1 block font-medium">API Key (stored encrypted at rest)</label>
                  <input
                    type="password"
                    disabled={!canManage}
                    value={aiKey}
                    onChange={(e) => setAiKey(e.target.value)}
                    placeholder={aiQuery.data?.api_key_configured ? "•••••••• (configured)" : "sk-..."}
                    className="w-full rounded border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
                  />
                </div>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    disabled={!canManage}
                    checked={aiExtEnabled}
                    onChange={(e) => setAiExtEnabled(e.target.checked)}
                  />
                  <span>Enable external provider transmission (requires workspace setting)</span>
                </label>
                <label className="flex items-start gap-2 rounded border border-amber-500/30 bg-amber-500/10 p-2.5">
                  <input
                    type="checkbox"
                    disabled={!canManage}
                    checked={aiDisclosure}
                    onChange={(e) => setAiDisclosure(e.target.checked)}
                    className="mt-0.5"
                  />
                  <span>
                    I acknowledge that redacted code excerpts, file paths, and finding metadata for
                    specific queries will be sent to this HTTPS endpoint. Raw archives and secrets
                    are never transmitted.
                  </span>
                </label>
              </>
            )}
            {canManage && (
              <Button type="submit" disabled={saveAi.isPending}>
                Save AI configuration
              </Button>
            )}
          </form>
        </Card>
      )}

      {tab === "audit" && (
        <Card className="p-4 text-xs">
          {!canManage ? (
            <PermissionDeniedBanner message="Admin role required to view workspace audit logs." />
          ) : auditQuery.isLoading ? (
            <LoadingBlock label="Loading audit log..." />
          ) : (
            <table className="w-full text-left">
              <thead className="border-b border-slate-200 dark:border-slate-800">
                <tr>
                  <th className="py-2">Time</th>
                  <th className="py-2">Actor</th>
                  <th className="py-2">Action</th>
                  <th className="py-2">Target</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200 dark:divide-slate-800">
                {(auditQuery.data?.items || []).map((entry) => (
                  <tr key={entry.id}>
                    <td className="py-2 text-slate-500">{formatDate(entry.created_at)}</td>
                    <td className="py-2">{entry.actor_label}</td>
                    <td className="py-2 font-mono">{entry.action}</td>
                    <td className="py-2 font-mono text-slate-500">
                      {entry.target_type} {entry.target_id?.slice(0, 8)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      )}

      {tab === "notifications" && (
        <Card className="max-w-xl space-y-4 p-5 text-xs">
          {notificationPreferencesQuery.isLoading ? (
            <LoadingBlock label="Loading notification preferences..." />
          ) : (
            <>
              <div>
                <label htmlFor="notification-severity" className="mb-1 block font-medium">
                  Notify me about findings at or above
                </label>
                <select
                  id="notification-severity"
                  value={notificationSeverity}
                  onChange={(event) => setNotificationSeverity(event.target.value as Severity)}
                  className="rounded border border-slate-300 bg-white px-2 py-2 dark:border-slate-700 dark:bg-slate-950"
                >
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                  <option value="info">Info</option>
                </select>
              </div>
              <div>
                <label className="flex items-center gap-2">
                  <input
                    type="checkbox"
                    checked={emailNotifications}
                    disabled={!notificationPreferencesQuery.data?.email_configured && !emailNotifications}
                    onChange={(event) => setEmailNotifications(event.target.checked)}
                  />
                  <span>Email me when new findings meet this severity.</span>
                </label>
                <p className="mt-1 text-slate-500">
                  {notificationPreferencesQuery.data?.email_configured
                    ? "Delivery is queued securely and retried automatically if the mail server is unavailable."
                    : "Email delivery is not configured for this Repozen deployment."}
                </p>
              </div>
              <Button
                onClick={() => saveNotificationPreferences.mutate()}
                disabled={saveNotificationPreferences.isPending}
              >
                Save notification preferences
              </Button>
            </>
          )}
        </Card>
      )}

      {tab === "account" && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <Card className="p-4 space-y-3 text-xs">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold">
              <KeyRound className="h-4 w-4" />
              <span>Change Password</span>
            </h2>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                changePassword.mutate();
              }}
              className="space-y-2.5"
            >
              <div>
                <label className="mb-1 block font-medium">Current password</label>
                <input
                  type="password"
                  required
                  value={curPw}
                  onChange={(e) => setCurPw(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-3 py-1.5 dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
              <div>
                <label className="mb-1 block font-medium">New password (min 10 chars)</label>
                <input
                  type="password"
                  required
                  minLength={10}
                  value={newPw}
                  onChange={(e) => setNewPw(e.target.value)}
                  className="w-full rounded border border-slate-300 bg-white px-3 py-1.5 dark:border-slate-700 dark:bg-slate-950"
                />
              </div>
              <Button type="submit" size="sm" disabled={changePassword.isPending}>
                Update password
              </Button>
            </form>
          </Card>

          <Card className="p-4 space-y-3 text-xs">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold">
              <Shield className="h-4 w-4" />
              <span>Active Sessions</span>
            </h2>
            {(sessionsQuery.data?.items || []).map((s) => (
              <div
                key={s.id}
                className="flex items-center justify-between rounded border border-slate-200 p-2 dark:border-slate-800"
              >
                <div>
                  <div className="font-medium">
                    {s.current ? "Current session" : "Session"} &middot; {s.ip_address || "unknown"}
                  </div>
                  <div className="text-[11px] text-slate-500">
                    Last used: {formatDate(s.last_used_at)}
                  </div>
                </div>
                {!s.current && (
                  <button
                    type="button"
                    onClick={() =>
                      apiFetch(`/auth/sessions/${s.id}`, { method: "DELETE" }).then(() =>
                        queryClient.invalidateQueries({ queryKey: ["auth", "sessions"] }),
                      )
                    }
                    className="text-rose-500 hover:underline"
                  >
                    Revoke
                  </button>
                )}
              </div>
            ))}
          </Card>
        </div>
      )}
    </div>
  );
}
