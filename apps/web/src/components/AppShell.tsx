import { useEffect, useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  Bot,
  FileBarChart2,
  FolderGit2,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  Plus,
  Settings,
  ShieldAlert,
  Sun,
  X,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { NotificationItem } from "../types/api";
import { Button, Modal } from "./ui";
import { cn } from "../lib/utils";

export function AppShell() {
  const {
    user,
    workspaces,
    activeWorkspace,
    setActiveWorkspaceId,
    logout,
    refreshAuth,
    theme,
    toggleTheme,
  } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [createWsOpen, setCreateWsOpen] = useState(false);
  const [wsName, setWsName] = useState("");
  const [wsDesc, setWsDesc] = useState("");
  const [wsError, setWsError] = useState("");
  const [notificationActionError, setNotificationActionError] = useState("");

  const {
    data: notifData,
    isLoading: notificationsLoading,
    error: notificationsError,
    refetch: refetchNotifications,
  } = useQuery<{ items: NotificationItem[]; unread: number }>({
    queryKey: ["notifications"],
    queryFn: () => apiFetch("/notifications?page_size=15"),
    enabled: Boolean(user),
    refetchInterval: 30_000,
  });

  const markRead = useMutation({
    mutationFn: (id: string) => apiFetch(`/notifications/${id}/read`, { method: "POST" }),
    onMutate: () => setNotificationActionError(""),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
    onError: (error: unknown) =>
      setNotificationActionError(
        error instanceof Error ? error.message : "Could not update this notification.",
      ),
  });

  const markAllRead = useMutation({
    mutationFn: () => apiFetch("/notifications/read-all", { method: "POST" }),
    onMutate: () => setNotificationActionError(""),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
    onError: (error: unknown) =>
      setNotificationActionError(
        error instanceof Error ? error.message : "Could not update notifications.",
      ),
  });

  const createWorkspace = useMutation({
    mutationFn: () =>
      apiFetch<{ id: string }>("/workspaces", {
        method: "POST",
        body: JSON.stringify({ name: wsName, description: wsDesc }),
      }),
    onSuccess: async (created) => {
      setCreateWsOpen(false);
      setWsName("");
      setWsDesc("");
      setWsError("");
      await refreshAuth();
      setActiveWorkspaceId(created.id);
    },
    onError: (err: unknown) => {
      setWsError(err instanceof Error ? err.message : "Failed to create workspace");
    },
  });

  const navItems = [
    { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
    { to: "/repositories", label: "Repositories", icon: FolderGit2 },
    { to: "/findings", label: "Findings", icon: ShieldAlert },
    { to: "/assistant", label: "AI Assistant", icon: Bot },
    { to: "/reports", label: "Reports", icon: FileBarChart2 },
    { to: "/settings", label: "Settings", icon: Settings },
  ];

  useEffect(() => {
    if (!notifOpen) return;

    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setNotifOpen(false);
        document.getElementById("notifications-trigger")?.focus();
      }
    };

    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [notifOpen]);

  const sidebarContent = (
    <div className="flex h-full flex-col justify-between p-3">
      <div className="space-y-4">
        <div className="flex items-center justify-between px-2 pt-1">
          <div className="flex items-center gap-2">
            <div className="flex h-8 w-8 items-center justify-center rounded-md bg-indigo-600 font-mono text-sm font-bold text-white">
              RZ
            </div>
            <div>
              <div className="text-sm font-semibold tracking-tight text-slate-900 dark:text-slate-100">
                Repozen
              </div>
              <div className="text-[10px] uppercase tracking-wider text-slate-500 dark:text-slate-400">
                Code &amp; AppSec
              </div>
            </div>
          </div>
          <button
            type="button"
            className="rounded p-1 text-slate-500 lg:hidden"
            onClick={() => setSidebarOpen(false)}
            aria-label="Close navigation"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="space-y-1.5 rounded-md border border-slate-200 bg-slate-50 p-2 dark:border-slate-800 dark:bg-slate-950/60">
          <div className="flex items-center justify-between">
            <label
              htmlFor="workspace-select"
              className="text-[11px] font-medium uppercase tracking-wider text-slate-500 dark:text-slate-400"
            >
              Workspace
            </label>
            <button
              type="button"
              onClick={() => setCreateWsOpen(true)}
              className="inline-flex items-center gap-0.5 text-[11px] font-medium text-indigo-600 hover:text-indigo-500 dark:text-indigo-400"
            >
              <Plus className="h-3 w-3" /> New
            </button>
          </div>
          <select
            id="workspace-select"
            aria-label="Select active workspace"
            value={activeWorkspace?.id || ""}
            onChange={(e) => {
              setActiveWorkspaceId(e.target.value);
              queryClient.invalidateQueries();
            }}
            className="w-full rounded border border-slate-300 bg-white px-2 py-1.5 text-xs font-medium text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          >
            {workspaces.map((w) => (
              <option key={w.id} value={w.id}>
                {w.name} ({w.role})
              </option>
            ))}
          </select>
        </div>

        <nav aria-label="Main navigation" className="space-y-1">
          {navItems.map(({ to, label, icon: Icon }) => (
            <NavLink
              key={to}
              to={to}
              onClick={() => setSidebarOpen(false)}
              className={({ isActive }) =>
                cn(
                  "flex items-center gap-2.5 rounded-md px-2.5 py-2 text-sm font-medium transition-colors",
                  isActive
                    ? "bg-indigo-600/10 text-indigo-600 dark:bg-indigo-500/15 dark:text-indigo-300"
                    : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-100",
                )
              }
            >
              <Icon className="h-4 w-4 shrink-0" />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
      </div>

      <div className="space-y-2 border-t border-slate-200 pt-3 dark:border-slate-800">
        <div className="px-2">
          <p className="truncate text-xs font-medium text-slate-900 dark:text-slate-100">
            {user?.name || user?.email}
          </p>
          <p className="truncate text-[11px] text-slate-500 dark:text-slate-400">{user?.email}</p>
        </div>
        <div className="flex items-center gap-1.5 px-1">
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle color theme"
            className="flex flex-1 items-center justify-center gap-1.5 rounded-md border border-slate-200 px-2 py-1.5 text-xs text-slate-600 hover:bg-slate-100 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            {theme === "dark" ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
            <span>{theme === "dark" ? "Light" : "Dark"}</span>
          </button>
          <button
            type="button"
            onClick={() => logout().then(() => navigate("/login"))}
            aria-label="Sign out"
            className="flex flex-1 items-center justify-center gap-1.5 rounded-md border border-slate-200 px-2 py-1.5 text-xs text-slate-600 hover:bg-slate-100 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            <LogOut className="h-3.5 w-3.5" />
            <span>Sign out</span>
          </button>
        </div>
      </div>
    </div>
  );

  const unreadCount = notifData?.unread || 0;

  return (
    <div className="flex min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
      {/* Desktop sidebar */}
      <aside className="hidden w-60 shrink-0 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900/60 lg:block">
        {sidebarContent}
      </aside>

      {/* Mobile sidebar */}
      {sidebarOpen && (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div
            className="fixed inset-0 bg-slate-950/60"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="relative z-10 w-64 border-r border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
            {sidebarContent}
          </aside>
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur-sm dark:border-slate-800 dark:bg-slate-950/90 lg:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              aria-label="Open navigation"
              className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800 lg:hidden"
            >
              <Menu className="h-5 w-5" />
            </button>
            <span className="text-xs text-slate-500 dark:text-slate-400">
              {activeWorkspace ? (
                <>
                  Workspace:{" "}
                  <strong className="font-semibold text-slate-900 dark:text-slate-100">
                    {activeWorkspace.name}
                  </strong>
                </>
              ) : (
                "No workspace selected"
              )}
            </span>
          </div>

          <div className="relative flex items-center gap-2">
            <button
              id="notifications-trigger"
              type="button"
              onClick={() => setNotifOpen((prev) => !prev)}
              aria-label={
                unreadCount > 0 ? `Notifications, ${unreadCount} unread` : "Notifications"
              }
              aria-expanded={notifOpen}
              aria-controls="notification-panel"
              className="relative rounded-md border border-slate-200 p-2 text-slate-600 hover:bg-slate-100 dark:border-slate-800 dark:text-slate-300 dark:hover:bg-slate-800"
            >
              <Bell className="h-4 w-4" />
              {unreadCount > 0 && (
                <span className="absolute -top-1 -right-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-rose-600 px-1 text-[10px] font-bold text-white">
                  {unreadCount > 99 ? "99+" : unreadCount}
                </span>
              )}
            </button>

            <section
              id="notification-panel"
              aria-label="Notifications"
              hidden={!notifOpen}
              className="absolute top-11 right-0 z-30 w-80 rounded-lg border border-slate-200 bg-white p-3 shadow-xl dark:border-slate-800 dark:bg-slate-900"
            >
                <div className="mb-2 flex items-center justify-between border-b border-slate-200 pb-2 dark:border-slate-800">
                  <h2 className="text-xs font-semibold">Notifications</h2>
                  {unreadCount > 0 && (
                    <button
                      type="button"
                      onClick={() => markAllRead.mutate()}
                      disabled={markAllRead.isPending}
                      className="text-xs text-indigo-600 hover:underline dark:text-indigo-400"
                    >
                      {markAllRead.isPending ? "Marking..." : "Mark all read"}
                    </button>
                  )}
                </div>
                {notificationActionError && (
                  <p className="mb-2 text-xs text-rose-600 dark:text-rose-400" role="alert">
                    {notificationActionError}
                  </p>
                )}
                <div className="max-h-72 space-y-2 overflow-y-auto">
                  {notificationsError ? (
                    <div className="py-2">
                      <p className="text-xs text-rose-600 dark:text-rose-400" role="alert">
                        Could not load notifications.
                      </p>
                      <button
                        type="button"
                        onClick={() => void refetchNotifications()}
                        className="mt-1 text-xs text-indigo-600 hover:underline dark:text-indigo-400"
                      >
                        Try again
                      </button>
                    </div>
                  ) : notificationsLoading ? (
                    <p className="py-4 text-center text-xs text-slate-500" role="status">
                      Loading notifications...
                    </p>
                  ) : (notifData?.items || []).length === 0 ? (
                    <p className="py-4 text-center text-xs text-slate-500">
                      No notifications yet.
                    </p>
                  ) : (
                    (notifData?.items || []).map((item) => (
                      <div
                        key={item.id}
                        className={cn(
                          "rounded border p-2 text-xs",
                          item.read_at
                            ? "border-slate-200 opacity-70 dark:border-slate-800"
                            : "border-indigo-500/30 bg-indigo-500/5",
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <span className="font-medium text-slate-900 dark:text-slate-100">
                            {item.title}
                          </span>
                          {!item.read_at && (
                            <button
                              type="button"
                              onClick={() => markRead.mutate(item.id)}
                              disabled={markRead.isPending}
                              className="shrink-0 text-[10px] text-indigo-600 hover:underline dark:text-indigo-400"
                            >
                              Read
                            </button>
                          )}
                        </div>
                        <p className="mt-0.5 text-[11px] text-slate-600 dark:text-slate-400">
                          {item.body}
                        </p>
                      </div>
                    ))
                  )}
                </div>
            </section>
          </div>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 lg:p-6">
          <Outlet />
        </main>
      </div>

      <Modal open={createWsOpen} onClose={() => setCreateWsOpen(false)} title="Create Workspace">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createWorkspace.mutate();
          }}
          className="space-y-3"
        >
          {wsError && <p className="text-xs text-rose-500">{wsError}</p>}
          <div>
            <label className="mb-1 block text-xs font-medium">Workspace name</label>
            <input
              required
              minLength={2}
              value={wsName}
              onChange={(e) => setWsName(e.target.value)}
              placeholder="Platform Security"
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs font-medium">Description</label>
            <textarea
              rows={2}
              value={wsDesc}
              onChange={(e) => setWsDesc(e.target.value)}
              placeholder="Repositories and findings for core services"
              className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-950"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setCreateWsOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" disabled={createWorkspace.isPending}>
              {createWorkspace.isPending ? "Creating..." : "Create"}
            </Button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
