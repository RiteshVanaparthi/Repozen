import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  Bot,
  GitBranch,
  History,
  KeyRound,
  Lock,
  Mail,
  Settings as SettingsIcon,
  Shield,
  ShieldCheck,
  Trash2,
  User as UserIcon,
  Users,
} from "lucide-react";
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
  SecurityPolicy,
  Severity,
  WorkspaceMemberItem,
} from "../types/api";
import {
  AlertBanner,
  Badge,
  Button,
  Card,
  CardHeader,
  ConfirmDialog,
  CopyButton,
  ErrorBanner,
  FormField,
  GlassPanel,
  Input,
  LoadingBlock,
  PageHeader,
  Pagination,
  PermissionDeniedBanner,
  Select,
  Switch,
} from "../components/ui";
import { useToast } from "../components/toast-context";
import { cn, formatDate } from "../lib/utils";

type SettingsTab =
  | "general"
  | "policy"
  | "members"
  | "github"
  | "ai"
  | "audit"
  | "notifications"
  | "account";

const SETTINGS_GROUPS: Array<{
  title: string;
  items: Array<{ key: SettingsTab; label: string; icon: React.ReactNode }>;
}> = [
  {
    title: "Workspace",
    items: [
      { key: "general", label: "General & Scanners", icon: <SettingsIcon className="h-3.5 w-3.5" /> },
      { key: "policy", label: "Security Policy", icon: <ShieldCheck className="h-3.5 w-3.5" /> },
      { key: "members", label: "Members & Invites", icon: <Users className="h-3.5 w-3.5" /> },
      { key: "github", label: "GitHub Integration", icon: <GitBranch className="h-3.5 w-3.5" /> },
      { key: "ai", label: "AI & Privacy", icon: <Bot className="h-3.5 w-3.5" /> },
      { key: "audit", label: "Audit Logs", icon: <History className="h-3.5 w-3.5" /> },
    ],
  },
  {
    title: "Personal",
    items: [
      { key: "notifications", label: "Notifications", icon: <Bell className="h-3.5 w-3.5" /> },
      { key: "account", label: "Account & Sessions", icon: <UserIcon className="h-3.5 w-3.5" /> },
    ],
  },
];

const VALID_TABS = new Set<SettingsTab>([
  "general",
  "policy",
  "members",
  "github",
  "ai",
  "audit",
  "notifications",
  "account",
]);

export function SettingsPage() {
  const { activeWorkspace, canManage, refreshAuth, user } = useAuth();
  const wsId = activeWorkspace?.id || "";
  const queryClient = useQueryClient();
  const toast = useToast();
  const [searchParams, setSearchParams] = useSearchParams();

  const urlTab = searchParams.get("tab") as SettingsTab | null;
  const tab: SettingsTab = urlTab && VALID_TABS.has(urlTab) ? urlTab : "general";

  const setTab = (next: SettingsTab) => {
    setSearchParams({ tab: next });
    setNotice("");
    setErrMsg("");
  };

  const [notice, setNotice] = useState("");
  const [errMsg, setErrMsg] = useState("");

  // General + scanner settings
  const [wsName, setWsName] = useState(activeWorkspace?.name || "");
  const [depScan, setDepScan] = useState(true);
  const [secScan, setSecScan] = useState(true);
  const [sastScan, setSastScan] = useState(true);
  const [allowExtAi, setAllowExtAi] = useState(false);
  const [hydratedWsId, setHydratedWsId] = useState("");

  // Security Policy
  const [policyThreshold, setPolicyThreshold] = useState<string>("");
  const [policyLicenses, setPolicyLicenses] = useState("");
  const [policyUnknownLicense, setPolicyUnknownLicense] = useState(false);
  const [policyReqDep, setPolicyReqDep] = useState(false);
  const [policyReqSec, setPolicyReqSec] = useState(false);
  const [policyReqSast, setPolicyReqSast] = useState(false);

  // Members & invitations
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"admin" | "developer" | "viewer">("developer");
  const [lastInviteUrl, setLastInviteUrl] = useState("");
  const [memberToRemove, setMemberToRemove] = useState<WorkspaceMemberItem | null>(null);

  // GitHub
  const [ghToken, setGhToken] = useState("");
  const [ghWebhookSecret, setGhWebhookSecret] = useState("");
  const [ghAutoScan, setGhAutoScan] = useState(true);
  const [ghPrSummary, setGhPrSummary] = useState(false);
  const [newWebhookInfo, setNewWebhookInfo] = useState<{ url?: string; secret?: string }>({});
  const [disconnectConfirmOpen, setDisconnectConfirmOpen] = useState(false);

  // AI
  const [aiProvider, setAiProvider] = useState<"disabled" | "ollama" | "openai_compatible">("disabled");
  const [aiUrl, setAiUrl] = useState("http://localhost:11434");
  const [aiModel, setAiModel] = useState("llama3.1");
  const [aiKey, setAiKey] = useState("");
  const [aiExtEnabled, setAiExtEnabled] = useState(false);
  const [aiDisclosure, setAiDisclosure] = useState(false);

  // Audit pagination
  const [auditPage, setAuditPage] = useState(1);

  // Account
  const [profileName, setProfileName] = useState(user?.name || "");
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");

  // Personal notification preferences
  const [notificationSeverity, setNotificationSeverity] = useState<Severity>("high");
  const [emailNotifications, setEmailNotifications] = useState(false);

  useEffect(() => {
    setProfileName(user?.name || "");
  }, [user?.name]);

  const wsQuery = useQuery<{
    name: string;
    settings: {
      scanners?: { dependency?: boolean; secret?: boolean; sast?: boolean };
      allow_external_ai?: boolean;
      security_policy?: SecurityPolicy;
    };
  }>({
    queryKey: ["workspace", wsId],
    queryFn: () => apiFetch(`/workspaces/${wsId}`),
    enabled: Boolean(wsId),
  });

  useEffect(() => {
    if (wsQuery.data && hydratedWsId !== wsId) {
      setHydratedWsId(wsId);
      setWsName(wsQuery.data.name || "");
      const sc = wsQuery.data.settings?.scanners || {};
      setDepScan(sc.dependency ?? true);
      setSecScan(sc.secret ?? true);
      setSastScan(sc.sast ?? true);
      setAllowExtAi(Boolean(wsQuery.data.settings?.allow_external_ai));
      const pol = wsQuery.data.settings?.security_policy || {};
      setPolicyThreshold(pol.severity_threshold || "");
      setPolicyLicenses((pol.blocked_licenses || []).join(", "));
      setPolicyUnknownLicense(Boolean(pol.unknown_license_is_violation));
      const req = pol.required_scanners || [];
      setPolicyReqDep(req.includes("dependency"));
      setPolicyReqSec(req.includes("secret"));
      setPolicyReqSast(req.includes("sast"));
    }
  }, [wsQuery.data, hydratedWsId, wsId]);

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
      setAiProvider(aiQuery.data.provider || "disabled");
      setAiUrl(aiQuery.data.base_url || "http://localhost:11434");
      setAiModel(aiQuery.data.model || "llama3.1");
      setAiExtEnabled(Boolean(aiQuery.data.external_enabled));
      setAiDisclosure(Boolean(aiQuery.data.disclosure_acknowledged));
    }
  }, [aiQuery.data]);

  const auditQuery = useQuery<{ items: AuditLogItem[]; total?: number }>({
    queryKey: ["audit", wsId, auditPage],
    queryFn: () => apiFetch(`/workspaces/${wsId}/audit-logs?page=${auditPage}&page_size=25`),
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
      setNotificationSeverity(notificationPreferencesQuery.data.notify_severity || "high");
      setEmailNotifications(Boolean(notificationPreferencesQuery.data.email_enabled));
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
      toast.success("Workspace settings updated");
      await refreshAuth();
      queryClient.invalidateQueries({ queryKey: ["workspace", wsId] });
      queryClient.invalidateQueries({ queryKey: ["ai", "config", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Failed to save"),
  });

  const savePolicy = useMutation({
    mutationFn: () => {
      const blocked = policyLicenses
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean);
      const required: Array<"dependency" | "secret" | "sast"> = [];
      if (policyReqDep) required.push("dependency");
      if (policyReqSec) required.push("secret");
      if (policyReqSast) required.push("sast");
      return apiFetch(`/workspaces/${wsId}/settings`, {
        method: "PATCH",
        body: JSON.stringify({
          security_policy: {
            severity_threshold: policyThreshold || null,
            blocked_licenses: blocked,
            unknown_license_is_violation: policyUnknownLicense,
            required_scanners: required,
          },
        }),
      });
    },
    onSuccess: () => {
      setErrMsg("");
      setNotice("Security policy saved.");
      toast.success("Security policy saved");
      queryClient.invalidateQueries({ queryKey: ["workspace", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Policy save failed"),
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
          ? `Invitation email to ${inv.email} could not be delivered. Retry when mail service is available.`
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

  const revokeInviteMutation = useMutation({
    mutationFn: (invitationId: string) =>
      apiFetch(`/workspaces/${wsId}/invitations/${invitationId}`, { method: "DELETE" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["invitations", wsId] });
      toast.info("Invitation revoked");
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Could not revoke invite"),
  });

  const roleMutation = useMutation({
    mutationFn: ({ memberId, role }: { memberId: string; role: Role }) =>
      apiFetch(`/workspaces/${wsId}/members/${memberId}`, {
        method: "PATCH",
        body: JSON.stringify({ role }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["members", wsId] });
      toast.success("Member role updated");
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Role change failed"),
  });

  const removeMemberMutation = useMutation({
    mutationFn: (memberId: string) =>
      apiFetch(`/workspaces/${wsId}/members/${memberId}`, { method: "DELETE" }),
    onSuccess: () => {
      setMemberToRemove(null);
      queryClient.invalidateQueries({ queryKey: ["members", wsId] });
      toast.info("Member removed");
    },
    onError: (e: unknown) => {
      setMemberToRemove(null);
      setErrMsg(e instanceof Error ? e.message : "Failed to remove member");
    },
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
      toast.success("GitHub connected");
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
      toast.success("GitHub preferences saved");
      queryClient.invalidateQueries({ queryKey: ["integrations", "github", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "GitHub update failed"),
  });

  const disconnectGh = useMutation({
    mutationFn: () => apiFetch(`/workspaces/${wsId}/integrations/github`, { method: "DELETE" }),
    onSuccess: () => {
      setDisconnectConfirmOpen(false);
      setNotice("GitHub integration disconnected.");
      toast.info("GitHub disconnected");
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
    onSuccess: (saved) => {
      setErrMsg("");
      setAiKey("");
      setNotice("AI provider configuration saved.");
      toast.success("AI configuration saved");
      queryClient.setQueryData(["ai", "config", wsId], saved);
      queryClient.invalidateQueries({ queryKey: ["ai", "config", wsId] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "AI config failed"),
  });

  const updateProfile = useMutation({
    mutationFn: () =>
      apiFetch("/auth/profile", {
        method: "PATCH",
        body: JSON.stringify({ name: profileName.trim() }),
      }),
    onSuccess: async () => {
      setErrMsg("");
      setNotice("Profile updated.");
      toast.success("Profile updated");
      await refreshAuth();
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Profile update failed"),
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
      toast.success("Password updated");
      queryClient.invalidateQueries({ queryKey: ["auth", "sessions"] });
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Password change failed"),
  });

  const revokeOthers = useMutation({
    mutationFn: () => apiFetch("/auth/sessions/revoke-others", { method: "POST" }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["auth", "sessions"] });
      toast.success("Other sessions revoked");
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Could not revoke sessions"),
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
      toast.success("Notification preferences saved");
      queryClient.setQueryData(["notifications", "settings"], preferences);
    },
    onError: (e: unknown) => setErrMsg(e instanceof Error ? e.message : "Failed to save preferences"),
  });

  return (
    <div className="space-y-5">
      <GlassPanel variant="primary" rim>
        <div className="relative z-10 p-5 sm:p-6">
          <PageHeader
            eyebrow="Configuration Center"
            title="Workspace & Account Settings"
            description="Manage scanners, security policies, members, GitHub integration, AI privacy controls, and account security."
            badge={
              activeWorkspace ? (
                <Badge tone="accent">
                  Role: <span className="capitalize">{activeWorkspace.role}</span>
                </Badge>
              ) : undefined
            }
          />
        </div>
      </GlassPanel>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Left Floating Glass Vertical Settings Navigation (scrollable pills on mobile) */}
        <div className="lg:col-span-3">
          <nav
            aria-label="Settings sections"
            className="rz-glass-subtle flex gap-1.5 overflow-x-auto rounded-[14px] p-2 lg:sticky lg:top-[82px] lg:flex-col lg:gap-4 lg:overflow-visible lg:p-3"
          >
            {SETTINGS_GROUPS.map((group) => (
              <div key={group.title} className="flex shrink-0 gap-1 lg:flex-col lg:space-y-0.5">
                <div className="rz-eyebrow hidden px-2.5 pb-1 lg:block">
                  {group.title}
                </div>
                {group.items.map((item) => {
                  const active = tab === item.key;
                  return (
                    <button
                      key={item.key}
                      type="button"
                      aria-pressed={active}
                      onClick={() => setTab(item.key)}
                      className={cn(
                        "flex shrink-0 cursor-pointer items-center gap-2 rounded-[10px] border px-3 py-2 text-left text-xs font-medium whitespace-nowrap transition-all duration-150",
                        active
                          ? "rz-nav-active text-[var(--text-primary)]"
                          : "border-transparent text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]/60 hover:text-[var(--text-primary)]",
                      )}
                    >
                      <span className={active ? "text-[var(--accent-text)]" : "text-[var(--text-faint)]"}>
                        {item.icon}
                      </span>
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            ))}
          </nav>
        </div>

        {/* Right Panel */}
        <div className="min-w-0 space-y-4 lg:col-span-9">
          {notice && <AlertBanner tone="success">{notice}</AlertBanner>}
          {errMsg && <ErrorBanner error={new Error(errMsg)} />}

          {/* GENERAL & SCANNERS */}
          {tab === "general" && (
            <Card className="max-w-2xl space-y-5 p-5">
              {!canManage && (
                <PermissionDeniedBanner message="Admin role or higher required to edit workspace settings." />
              )}
              {wsQuery.isPending ? (
                <LoadingBlock label="Loading workspace settings..." />
              ) : (
              <>
              <FormField label="Workspace name" htmlFor="settings-ws-name">
                <Input
                  id="settings-ws-name"
                  disabled={!canManage}
                  value={wsName}
                  onChange={(e) => setWsName(e.target.value)}
                />
              </FormField>

              <div className="space-y-3 border-t border-[var(--border-subtle)] pt-4">
                <h2 className="text-[13px] font-semibold text-[var(--text-primary)]">
                  Enabled Scanners
                </h2>
                <Switch
                  disabled={!canManage}
                  checked={depScan}
                  onChange={setDepScan}
                  label="Dependency inventory & OSV vulnerability checks"
                  description="Parses lockfiles and manifests across npm, Yarn, pnpm, Python, Go, Rust, and Java."
                />
                <Switch
                  disabled={!canManage}
                  checked={secScan}
                  onChange={setSecScan}
                  label="Secret detection (Gitleaks / built-in fallback)"
                  description="Masks detected secret values across UI, logs, notifications, and exports."
                />
                <Switch
                  disabled={!canManage}
                  checked={sastScan}
                  onChange={setSastScan}
                  label="Static analysis (Semgrep / built-in fallback)"
                  description="Runs pinned local rulesets with explicit degraded-mode warnings if binaries are absent."
                />
              </div>

              <div className="border-t border-[var(--border-subtle)] pt-4">
                <Switch
                  disabled={!canManage}
                  checked={allowExtAi}
                  onChange={setAllowExtAi}
                  label="Allow external AI providers in this workspace"
                  description="Off by default. Requires explicit per-provider disclosure acknowledgement in AI & Privacy."
                />
              </div>

              {canManage && (
                <div className="flex justify-end border-t border-[var(--border-subtle)] pt-4">
                  <Button
                    onClick={() => saveGeneral.mutate()}
                    loading={saveGeneral.isPending}
                  >
                    Save settings
                  </Button>
                </div>
              )}
              </>
              )}
            </Card>
          )}

          {/* SECURITY POLICY */}
          {tab === "policy" && (
            <Card className="max-w-2xl space-y-5 p-5">
              <div>
                <h2 className="text-sm font-semibold text-[var(--text-primary)]">
                  Workspace Security Policy
                </h2>
                <p className="mt-0.5 text-xs text-[var(--text-muted)]">
                  Evaluated on completed scans and surfaced inside scan provenance (
                  <code className="font-mono text-[11px] text-[var(--text-secondary)]">
                    scan.stats.security_policy
                  </code>
                  ).
                </p>
              </div>
              {!canManage && (
                <PermissionDeniedBanner message="Admin role or higher required to edit security policies." />
              )}
              {wsQuery.isPending ? (
                <LoadingBlock label="Loading security policy..." />
              ) : (
              <>
              <FormField
                label="Severity failure threshold"
                htmlFor="policy-threshold"
                hint="Findings at or above this severity trigger a policy violation on scan completion."
              >
                <Select
                  id="policy-threshold"
                  disabled={!canManage}
                  value={policyThreshold}
                  onChange={(e) => setPolicyThreshold(e.target.value)}
                >
                  <option value="">No severity threshold</option>
                  <option value="critical">Critical</option>
                  <option value="high">High</option>
                  <option value="medium">Medium</option>
                  <option value="low">Low</option>
                  <option value="info">Info</option>
                </Select>
              </FormField>

              <FormField
                label="Blocked SPDX license identifiers"
                htmlFor="policy-licenses"
                hint="Comma-separated list (e.g. GPL-3.0, AGPL-3.0, SSPL-1.0)."
              >
                <Input
                  id="policy-licenses"
                  disabled={!canManage}
                  value={policyLicenses}
                  onChange={(e) => setPolicyLicenses(e.target.value)}
                  placeholder="GPL-3.0, AGPL-3.0"
                  className="font-mono text-xs"
                />
              </FormField>

              <Switch
                disabled={!canManage}
                checked={policyUnknownLicense}
                onChange={setPolicyUnknownLicense}
                label="Treat unknown licenses as policy violations"
                description="Flags packages whose manifest metadata omits license identifiers."
              />

              <div className="space-y-3 border-t border-[var(--border-subtle)] pt-4">
                <div className="text-xs font-semibold text-[var(--text-primary)]">
                  Required Scanners for Complete Coverage
                </div>
                <Switch
                  disabled={!canManage}
                  checked={policyReqDep}
                  onChange={setPolicyReqDep}
                  label="Dependency scanner"
                />
                <Switch
                  disabled={!canManage}
                  checked={policyReqSec}
                  onChange={setPolicyReqSec}
                  label="Secret scanner"
                />
                <Switch
                  disabled={!canManage}
                  checked={policyReqSast}
                  onChange={setPolicyReqSast}
                  label="SAST scanner"
                />
              </div>

              {canManage && (
                <div className="flex justify-end border-t border-[var(--border-subtle)] pt-4">
                  <Button
                    onClick={() => savePolicy.mutate()}
                    loading={savePolicy.isPending}
                  >
                    Save security policy
                  </Button>
                </div>
              )}
              </>
              )}
            </Card>
          )}

          {/* MEMBERS & INVITES */}
          {tab === "members" && (
            <div className="space-y-4">
              <Card className="overflow-hidden">
                <CardHeader
                  title="Workspace Members"
                  description="Manage member access and workspace roles"
                  icon={<Users className="h-4 w-4" />}
                />
                {membersQuery.isLoading ? (
                  <LoadingBlock label="Loading members..." />
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[540px] text-left text-xs">
                      <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
                        <tr>
                          <th className="px-4 py-2.5">User</th>
                          <th className="px-4 py-2.5">Role</th>
                          <th className="px-4 py-2.5">Joined</th>
                          {canManage && <th className="px-4 py-2.5 text-right">Actions</th>}
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-subtle)]">
                        {(membersQuery.data || []).map((m) => (
                          <tr key={m.id} className="hover:bg-[var(--bg-subtle)]/40">
                            <td className="px-4 py-2.5">
                              <div className="font-medium text-[var(--text-primary)]">
                                {m.name || m.email}
                              </div>
                              <div className="text-[11px] text-[var(--text-muted)]">{m.email}</div>
                            </td>
                            <td className="px-4 py-2.5">
                              {canManage ? (
                                <Select
                                  value={m.role}
                                  aria-label={`Role for ${m.email}`}
                                  onChange={(e) =>
                                    roleMutation.mutate({
                                      memberId: m.id,
                                      role: e.target.value as Role,
                                    })
                                  }
                                  fullWidth={false}
                                  compact
                                  className="min-w-[118px]"
                                >
                                  <option value="owner">owner</option>
                                  <option value="admin">admin</option>
                                  <option value="developer">developer</option>
                                  <option value="viewer">viewer</option>
                                </Select>
                              ) : (
                                <Badge tone="neutral">{m.role}</Badge>
                              )}
                            </td>
                            <td className="px-4 py-2.5 text-[var(--text-muted)]">
                              {formatDate(m.created_at)}
                            </td>
                            {canManage && (
                              <td className="px-4 py-2.5 text-right">
                                {m.user_id !== user?.id && (
                                  <Button
                                    size="xs"
                                    variant="ghost"
                                    aria-label={`Remove ${m.email}`}
                                    onClick={() => setMemberToRemove(m)}
                                    className="text-[var(--danger-text)] hover:bg-[var(--danger-subtle)]"
                                  >
                                    <Trash2 className="h-3.5 w-3.5" />
                                  </Button>
                                )}
                              </td>
                            )}
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Card>

              {canManage && (
                <Card className="space-y-4 p-5 text-xs">
                  <div>
                    <h2 className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
                      <Mail className="h-4 w-4 text-[var(--text-muted)]" />
                      <span>Invite Member</span>
                    </h2>
                  </div>
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      inviteMutation.mutate();
                    }}
                    className="flex flex-wrap gap-2"
                  >
                    <Input
                      type="email"
                      required
                      value={inviteEmail}
                      onChange={(e) => setInviteEmail(e.target.value)}
                      placeholder="teammate@company.com"
                      className="h-9 min-w-[200px] flex-1 text-xs"
                    />
                    <Select
                      value={inviteRole}
                      aria-label="Invited role"
                      onChange={(e) =>
                        setInviteRole(e.target.value as "admin" | "developer" | "viewer")
                      }
                      fullWidth={false}
                      className="min-w-[125px] text-xs"
                    >
                      <option value="viewer">Viewer</option>
                      <option value="developer">Developer</option>
                      <option value="admin">Admin</option>
                    </Select>
                    <Button type="submit" size="sm" loading={inviteMutation.isPending}>
                      Send invite
                    </Button>
                  </form>

                  {lastInviteUrl && (
                    <div className="flex items-center justify-between gap-2 rounded-md border border-[var(--accent-border)] bg-[var(--accent-subtle)] px-3 py-2">
                      <span className="min-w-0 truncate font-mono text-[11px] text-[var(--text-primary)]">
                        Dev invite link: {lastInviteUrl}
                      </span>
                      <CopyButton text={lastInviteUrl} label="Copy" />
                    </div>
                  )}

                  {(invitesQuery.data || []).length > 0 && (
                    <div className="space-y-2 border-t border-[var(--border-subtle)] pt-3">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                        Pending &amp; Past Invitations
                      </div>
                      <ul className="divide-y divide-[var(--border-subtle)]">
                        {invitesQuery.data!.map((inv) => (
                          <li
                            key={inv.id}
                            className="flex flex-wrap items-center justify-between gap-2 py-2"
                          >
                            <div>
                              <span className="font-medium text-[var(--text-primary)]">
                                {inv.email}
                              </span>{" "}
                              <Badge tone="neutral">{inv.role}</Badge>
                              {inv.email_delivery && (
                                <Badge
                                  tone={
                                    inv.email_delivery === "sent"
                                      ? "success"
                                      : inv.email_delivery === "failed"
                                        ? "danger"
                                        : "neutral"
                                  }
                                  className="ml-1.5"
                                >
                                  Email {inv.email_delivery}
                                </Badge>
                              )}
                            </div>
                            <div className="flex items-center gap-3 text-[11px] text-[var(--text-muted)]">
                              <span>
                                {inv.accepted_at
                                  ? "Accepted"
                                  : `Expires ${formatDate(inv.expires_at)}`}
                              </span>
                              {!inv.accepted_at && (
                                <button
                                  type="button"
                                  onClick={() => revokeInviteMutation.mutate(inv.id)}
                                  className="cursor-pointer font-medium text-[var(--danger-text)] hover:underline"
                                >
                                  Revoke
                                </button>
                              )}
                            </div>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                </Card>
              )}
            </div>
          )}

          {/* GITHUB INTEGRATION */}
          {tab === "github" && (
            <Card className="max-w-2xl space-y-5 p-5 text-xs">
              {!canManage && (
                <PermissionDeniedBanner message="Admin role required to configure GitHub integration." />
              )}
              {ghQuery.isPending ? (
                <LoadingBlock label="Loading GitHub integration..." />
              ) : ghQuery.data?.connected ? (
                <div className="space-y-4">
                  <AlertBanner tone="success" title="GitHub Connected">
                    Connected as <strong>{ghQuery.data.external_account || "GitHub"}</strong>
                  </AlertBanner>
                  <Switch
                    disabled={!canManage}
                    checked={ghAutoScan}
                    onChange={setGhAutoScan}
                    label="Automatically scan on push & pull request webhooks"
                  />
                  <Switch
                    disabled={!canManage}
                    checked={ghPrSummary}
                    onChange={setGhPrSummary}
                    label="Post redacted scan summary comment to pull requests"
                    description="Opt-in. Secret values are never posted to GitHub comments."
                  />
                  {newWebhookInfo.url && (
                    <div className="space-y-2 rounded-md border border-[var(--border-default)] bg-[var(--bg-inset)] p-3 font-mono text-[11px]">
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate">Webhook URL: {newWebhookInfo.url}</span>
                        <CopyButton text={newWebhookInfo.url} label="Copy" />
                      </div>
                      {newWebhookInfo.secret && (
                        <div className="flex items-center justify-between gap-2 text-[var(--warning-text)]">
                          <span className="truncate">
                            Webhook Secret (shown once): {newWebhookInfo.secret}
                          </span>
                          <CopyButton text={newWebhookInfo.secret} label="Copy" />
                        </div>
                      )}
                    </div>
                  )}
                  {canManage && (
                    <div className="flex flex-wrap gap-2 border-t border-[var(--border-subtle)] pt-4">
                      <Button
                        size="sm"
                        loading={updateGh.isPending}
                        onClick={() => updateGh.mutate()}
                      >
                        Save GitHub preferences
                      </Button>
                      <Button
                        size="sm"
                        variant="danger"
                        onClick={() => setDisconnectConfirmOpen(true)}
                      >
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
                  className="space-y-4"
                >
                  <FormField
                    label="GitHub Personal Access Token"
                    htmlFor="gh-pat-input"
                    required
                    hint="Read-only repo scope recommended. Stored encrypted at rest."
                  >
                    <Input
                      id="gh-pat-input"
                      type="password"
                      required
                      disabled={!canManage}
                      value={ghToken}
                      onChange={(e) => setGhToken(e.target.value)}
                    />
                  </FormField>
                  <FormField
                    label="Webhook secret (optional)"
                    htmlFor="gh-secret-input"
                    hint="Auto-generated securely if left empty."
                  >
                    <Input
                      id="gh-secret-input"
                      type="password"
                      disabled={!canManage}
                      value={ghWebhookSecret}
                      onChange={(e) => setGhWebhookSecret(e.target.value)}
                    />
                  </FormField>
                  <Switch
                    disabled={!canManage}
                    checked={ghAutoScan}
                    onChange={setGhAutoScan}
                    label="Enable automatic scans on webhook events"
                  />
                  <Switch
                    disabled={!canManage}
                    checked={ghPrSummary}
                    onChange={setGhPrSummary}
                    label="Post summary comment on pull requests"
                  />
                  {canManage && (
                    <Button type="submit" loading={connectGh.isPending}>
                      Connect GitHub
                    </Button>
                  )}
                </form>
              )}
            </Card>
          )}

          {/* AI & PRIVACY */}
          {tab === "ai" && (
            <Card className="max-w-2xl space-y-5 p-5 text-xs">
              {!canManage && (
                <PermissionDeniedBanner message="Admin role required to configure AI providers." />
              )}
              {aiQuery.isPending ? (
                <LoadingBlock label="Loading AI provider settings..." />
              ) : (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  saveAi.mutate();
                }}
                className="space-y-4"
              >
                <FormField label="AI Provider Mode" htmlFor="ai-provider-mode">
                  <Select
                    id="ai-provider-mode"
                    disabled={!canManage}
                    value={aiProvider}
                    onChange={(e) =>
                      setAiProvider(e.target.value as "disabled" | "ollama" | "openai_compatible")
                    }
                  >
                    <option value="disabled">Disabled (core search/scanning fully functional)</option>
                    <option value="ollama">Local Ollama</option>
                    <option value="openai_compatible">External OpenAI-Compatible (opt-in)</option>
                  </Select>
                </FormField>

                {aiProvider !== "disabled" && (
                  <>
                    <FormField
                      label={
                        aiProvider === "ollama"
                          ? "Base URL (managed by deployment)"
                          : "Base URL"
                      }
                      htmlFor="ai-base-url"
                      hint={
                        aiProvider === "ollama"
                          ? "Configure the Ollama endpoint with REPOZEN_OLLAMA_BASE_URL on the Repozen server."
                          : "Must use HTTPS and resolve to a public host."
                      }
                    >
                      <Input
                        id="ai-base-url"
                        required
                        disabled={!canManage || aiProvider === "ollama"}
                        value={aiUrl}
                        onChange={(e) => setAiUrl(e.target.value)}
                        placeholder={
                          aiProvider === "ollama"
                            ? "http://localhost:11434"
                            : "https://api.openai.com/v1"
                        }
                        className="font-mono text-xs"
                      />
                    </FormField>

                    <FormField label="Model" htmlFor="ai-model-name">
                      <Input
                        id="ai-model-name"
                        required
                        disabled={!canManage}
                        value={aiModel}
                        onChange={(e) => setAiModel(e.target.value)}
                      />
                    </FormField>
                  </>
                )}

                {aiProvider === "openai_compatible" && (
                  <>
                    <FormField
                      label="API Key (stored encrypted at rest)"
                      htmlFor="ai-api-key"
                    >
                      <Input
                        id="ai-api-key"
                        type="password"
                        disabled={!canManage}
                        value={aiKey}
                        onChange={(e) => setAiKey(e.target.value)}
                        placeholder={
                          aiQuery.data?.api_key_configured ? "•••••••• (configured)" : "sk-..."
                        }
                      />
                    </FormField>

                    <Switch
                      disabled={!canManage}
                      checked={aiExtEnabled}
                      onChange={setAiExtEnabled}
                      label="Enable external provider transmission"
                      description="Requires workspace-level external AI opt-in in General & Scanners."
                    />

                    <label className="flex cursor-pointer items-start gap-2.5 rounded-md border border-[var(--warning-border)] bg-[var(--warning-subtle)] p-3 leading-relaxed text-[var(--warning-text)]">
                      <input
                        type="checkbox"
                        disabled={!canManage}
                        checked={aiDisclosure}
                        onChange={(e) => setAiDisclosure(e.target.checked)}
                        className="mt-0.5 accent-[var(--accent)]"
                      />
                      <span>
                        I acknowledge that redacted code excerpts, file paths, and finding metadata
                        for specific queries will be sent to this HTTPS endpoint. Raw archives and
                        secrets are never transmitted.
                      </span>
                    </label>
                  </>
                )}

                {canManage && (
                  <div className="flex justify-end border-t border-[var(--border-subtle)] pt-4">
                    <Button type="submit" loading={saveAi.isPending}>
                      Save AI configuration
                    </Button>
                  </div>
                )}
              </form>
              )}
            </Card>
          )}

          {/* AUDIT LOGS */}
          {tab === "audit" && (
            <Card className="overflow-hidden">
              <CardHeader
                title="Audit Logs"
                description="Immutable workspace security and administrative events"
                icon={<Lock className="h-4 w-4" />}
              />
              {!canManage ? (
                <div className="p-4">
                  <PermissionDeniedBanner message="Admin role required to view workspace audit logs." />
                </div>
              ) : auditQuery.isLoading ? (
                <LoadingBlock label="Loading audit log..." />
              ) : (auditQuery.data?.items || []).length === 0 ? (
                <div className="p-8 text-center text-xs text-[var(--text-muted)]">
                  No audit log entries recorded yet.
                </div>
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[620px] text-left text-xs">
                      <thead className="border-b border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[11px] font-medium uppercase tracking-wider text-[var(--text-muted)]">
                        <tr>
                          <th className="px-4 py-2.5">Time</th>
                          <th className="px-4 py-2.5">Actor</th>
                          <th className="px-4 py-2.5">Action</th>
                          <th className="px-4 py-2.5">Target</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--border-subtle)]">
                        {auditQuery.data!.items.map((entry) => (
                          <tr key={entry.id} className="hover:bg-[var(--bg-subtle)]/40">
                            <td className="whitespace-nowrap px-4 py-2.5 text-[var(--text-muted)]">
                              {formatDate(entry.created_at)}
                            </td>
                            <td className="px-4 py-2.5 text-[var(--text-primary)]">
                              {entry.actor_label}
                            </td>
                            <td className="px-4 py-2.5 font-mono text-[11px] text-[var(--accent-text)]">
                              {entry.action}
                            </td>
                            <td className="px-4 py-2.5 font-mono text-[11px] text-[var(--text-muted)]">
                              {entry.target_type} {entry.target_id?.slice(0, 8)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pagination
                    page={auditPage}
                    pageSize={25}
                    total={auditQuery.data?.total ?? auditQuery.data!.items.length}
                    onPageChange={setAuditPage}
                  />
                </>
              )}
            </Card>
          )}

          {/* NOTIFICATIONS */}
          {tab === "notifications" && (
            <Card className="max-w-2xl space-y-5 p-5 text-xs">
              {notificationPreferencesQuery.isPending ? (
                <LoadingBlock label="Loading notification preferences..." />
              ) : (
                <>
                  <FormField
                    label="Notify me about findings at or above"
                    htmlFor="notification-severity"
                  >
                    <Select
                      id="notification-severity"
                      value={notificationSeverity}
                      onChange={(event) => setNotificationSeverity(event.target.value as Severity)}
                    >
                      <option value="critical">Critical</option>
                      <option value="high">High</option>
                      <option value="medium">Medium</option>
                      <option value="low">Low</option>
                      <option value="info">Info</option>
                    </Select>
                  </FormField>

                  <div className="space-y-2 border-t border-[var(--border-subtle)] pt-4">
                    <label className="flex cursor-pointer items-center gap-2.5">
                      <input
                        type="checkbox"
                        checked={Boolean(emailNotifications)}
                        disabled={
                          !notificationPreferencesQuery.data?.email_configured &&
                          !emailNotifications
                        }
                        onChange={(event) => setEmailNotifications(event.target.checked)}
                        className="accent-[var(--accent)]"
                      />
                      <span className="text-[13px] font-medium text-[var(--text-primary)]">
                        Email me when new findings meet this severity.
                      </span>
                    </label>
                    <p className="text-[11px] leading-relaxed text-[var(--text-muted)]">
                      {notificationPreferencesQuery.data?.email_configured
                        ? "Delivery is queued securely and retried automatically if the mail server is unavailable."
                        : "Email delivery is not configured for this Repozen deployment."}
                    </p>
                  </div>

                  <div className="flex justify-end border-t border-[var(--border-subtle)] pt-4">
                    <Button
                      onClick={() => saveNotificationPreferences.mutate()}
                      loading={saveNotificationPreferences.isPending}
                    >
                      Save notification preferences
                    </Button>
                  </div>
                </>
              )}
            </Card>
          )}

          {/* ACCOUNT & SESSIONS */}
          {tab === "account" && (
            <div className="space-y-4">
              <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                <Card className="space-y-4 p-5 text-xs">
                  <h2 className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
                    <UserIcon className="h-4 w-4 text-[var(--text-muted)]" />
                    <span>Profile</span>
                  </h2>
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      if (profileName.trim()) updateProfile.mutate();
                    }}
                    className="space-y-3"
                  >
                    <FormField label="Display name" htmlFor="profile-name-input">
                      <Input
                        id="profile-name-input"
                        required
                        minLength={1}
                        value={profileName}
                        onChange={(e) => setProfileName(e.target.value)}
                      />
                    </FormField>
                    <FormField label="Email address" htmlFor="profile-email-readonly">
                      <Input
                        id="profile-email-readonly"
                        value={user?.email || ""}
                        disabled
                      />
                    </FormField>
                    <Button type="submit" size="sm" loading={updateProfile.isPending}>
                      Update profile
                    </Button>
                  </form>
                </Card>

                <Card className="space-y-4 p-5 text-xs">
                  <h2 className="flex items-center gap-2 text-sm font-semibold text-[var(--text-primary)]">
                    <KeyRound className="h-4 w-4 text-[var(--text-muted)]" />
                    <span>Change Password</span>
                  </h2>
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      changePassword.mutate();
                    }}
                    className="space-y-3"
                  >
                    <FormField label="Current password" htmlFor="cur-pw-input">
                      <Input
                        id="cur-pw-input"
                        type="password"
                        required
                        value={curPw}
                        onChange={(e) => setCurPw(e.target.value)}
                      />
                    </FormField>
                    <FormField label="New password (min 10 chars)" htmlFor="new-pw-input">
                      <Input
                        id="new-pw-input"
                        type="password"
                        required
                        minLength={10}
                        value={newPw}
                        onChange={(e) => setNewPw(e.target.value)}
                      />
                    </FormField>
                    <Button type="submit" size="sm" loading={changePassword.isPending}>
                      Update password
                    </Button>
                  </form>
                </Card>
              </div>

              <Card className="overflow-hidden">
                <CardHeader
                  title="Active Sessions"
                  description="Devices currently signed in to this Repozen account"
                  icon={<Shield className="h-4 w-4" />}
                  actions={
                    (sessionsQuery.data?.items || []).some((s) => !s.current) ? (
                      <Button
                        size="xs"
                        variant="secondary"
                        loading={revokeOthers.isPending}
                        onClick={() => revokeOthers.mutate()}
                      >
                        Revoke other sessions
                      </Button>
                    ) : undefined
                  }
                />
                <div className="divide-y divide-[var(--border-subtle)] text-xs">
                  {(sessionsQuery.data?.items || []).map((s) => (
                    <div
                      key={s.id}
                      className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2 font-medium text-[var(--text-primary)]">
                          <span>{s.ip_address || "Unknown IP"}</span>
                          {s.current && <Badge tone="success">Current session</Badge>}
                        </div>
                        <div className="mt-0.5 truncate text-[11px] text-[var(--text-muted)]">
                          Last used: {formatDate(s.last_used_at)}
                          {s.user_agent ? ` · ${s.user_agent.slice(0, 64)}` : ""}
                        </div>
                      </div>
                      {!s.current && (
                        <button
                          type="button"
                          onClick={() =>
                            void apiFetch(`/auth/sessions/${s.id}`, { method: "DELETE" })
                              .then(() => {
                                toast.info("Session revoked");
                                return queryClient.invalidateQueries({ queryKey: ["auth", "sessions"] });
                              })
                              .catch((err: unknown) =>
                                toast.error(
                                  "Could not revoke session",
                                  err instanceof Error ? err.message : undefined,
                                ),
                              )
                          }
                          className="cursor-pointer font-medium text-[var(--danger-text)] hover:underline"
                        >
                          Revoke
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </Card>
            </div>
          )}
        </div>
      </div>

      <ConfirmDialog
        open={Boolean(memberToRemove)}
        onClose={() => setMemberToRemove(null)}
        onConfirm={() => memberToRemove && removeMemberMutation.mutate(memberToRemove.id)}
        title="Remove Workspace Member"
        confirmLabel="Remove member"
        isPending={removeMemberMutation.isPending}
        description={
          <>
            Remove <strong>{memberToRemove?.email}</strong> from {activeWorkspace?.name}? They will
            immediately lose access to repositories and findings in this workspace.
          </>
        }
      />

      <ConfirmDialog
        open={disconnectConfirmOpen}
        onClose={() => setDisconnectConfirmOpen(false)}
        onConfirm={() => disconnectGh.mutate()}
        title="Disconnect GitHub Integration"
        confirmLabel="Disconnect"
        isPending={disconnectGh.isPending}
        description="Automatic push/PR webhook scans and PR summary comments will stop until reconnected."
      />
    </div>
  );
}
