import { useEffect, useMemo, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Bell,
  Bot,
  Check,
  ChevronsUpDown,
  Command,
  FileBarChart2,
  FolderGit2,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Plus,
  Settings,
  ShieldAlert,
  Sun,
  User as UserIcon,
  X,
} from "lucide-react";
import { apiFetch } from "../lib/api";
import { useAuth } from "../lib/useAuth";
import type { NotificationItem, Repository } from "../types/api";
import { Button, DropdownMenu, FormField, Input, Modal, Textarea } from "./ui";
import { CommandPalette } from "./CommandPalette";
import { useToast } from "./toast-context";
import { cn, formatRelativeTime, getInitials } from "../lib/utils";

const ROUTE_LABELS: Record<string, string> = {
  "/dashboard": "Dashboard",
  "/repositories": "Repositories",
  "/findings": "Findings",
  "/assistant": "AI Assistant",
  "/reports": "Reports",
  "/settings": "Settings",
};

const NAV_GROUPS = [
  {
    label: "Platform",
    items: [
      { to: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
      { to: "/repositories", label: "Repositories", icon: FolderGit2 },
      { to: "/findings", label: "Findings", icon: ShieldAlert },
    ],
  },
  {
    label: "Intelligence",
    items: [
      { to: "/assistant", label: "AI Assistant", icon: Bot },
      { to: "/reports", label: "Reports", icon: FileBarChart2 },
    ],
  },
  {
    label: "Workspace",
    items: [{ to: "/settings", label: "Settings", icon: Settings }],
  },
];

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
  const location = useLocation();
  const queryClient = useQueryClient();
  const toast = useToast();

  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState<boolean>(() => {
    if (typeof localStorage === "undefined") return false;
    return localStorage.getItem("repozen_sidebar_collapsed") === "true";
  });
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [createWsOpen, setCreateWsOpen] = useState(false);
  const [wsName, setWsName] = useState("");
  const [wsDesc, setWsDesc] = useState("");
  const [wsError, setWsError] = useState("");
  const [notificationActionError, setNotificationActionError] = useState("");
  const notifContainerRef = useRef<HTMLDivElement>(null);

  const toggleSidebarCollapsed = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      if (typeof localStorage !== "undefined") {
        localStorage.setItem("repozen_sidebar_collapsed", String(next));
      }
      return next;
    });
  };

  // Global Ctrl/Cmd + K shortcut for command palette
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPaletteOpen((prev) => !prev);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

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

  // Read cached repositories for command palette (does not block shell if empty)
  const reposForPaletteQuery = useQuery<{ items: Repository[] }>({
    queryKey: ["repositories", activeWorkspace?.id || ""],
    queryFn: () => apiFetch(`/workspaces/${activeWorkspace?.id}/repositories`),
    enabled: Boolean(activeWorkspace?.id && paletteOpen),
    staleTime: 60_000,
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
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
      toast.success("All notifications marked as read");
    },
    onError: (error: unknown) =>
      setNotificationActionError(
        error instanceof Error ? error.message : "Could not update notifications.",
      ),
  });

  const createWorkspace = useMutation({
    mutationFn: async () => {
      const name = wsName.trim();
      const created = await apiFetch<{ id: string; name?: string }>("/workspaces", {
        method: "POST",
        body: JSON.stringify({ name, description: wsDesc.trim() }),
      });
      return { ...created, displayName: created.name || name };
    },
    onSuccess: async (created) => {
      setCreateWsOpen(false);
      setWsName("");
      setWsDesc("");
      setWsError("");
      await refreshAuth();
      setActiveWorkspaceId(created.id);
      toast.success("Workspace created", `Switched to ${created.displayName}`);
    },
    onError: (err: unknown) => {
      setWsError(err instanceof Error ? err.message : "Failed to create workspace");
    },
  });

  // Close notification popover on Escape or outside click
  useEffect(() => {
    if (!notifOpen) return;

    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setNotifOpen(false);
        document.getElementById("notifications-trigger")?.focus();
      }
    };
    const closeOnOutsideClick = (event: MouseEvent) => {
      if (
        notifContainerRef.current &&
        !notifContainerRef.current.contains(event.target as Node)
      ) {
        setNotifOpen(false);
      }
    };

    document.addEventListener("keydown", closeOnEscape);
    document.addEventListener("mousedown", closeOnOutsideClick);
    return () => {
      document.removeEventListener("keydown", closeOnEscape);
      document.removeEventListener("mousedown", closeOnOutsideClick);
    };
  }, [notifOpen]);

  // Close mobile drawer on route change or Escape
  useEffect(() => {
    setSidebarOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!sidebarOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setSidebarOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [sidebarOpen]);

  const currentPageLabel = useMemo(() => {
    if (location.pathname.startsWith("/repositories/")) return "Repository";
    if (location.pathname.startsWith("/findings/")) return "Finding Details";
    return ROUTE_LABELS[location.pathname] || "Workspace";
  }, [location.pathname]);

  const unreadCount = notifData?.unread || 0;
  const userInitials = getInitials(user?.name, user?.email);

  const handleWorkspaceSwitch = (id: string) => {
    setActiveWorkspaceId(id);
    queryClient.invalidateQueries();
    toast.info("Workspace switched");
  };

  const renderSidebar = (compact: boolean, mobile = false) => (
    <div className="flex h-full flex-col justify-between">
      <div className={cn("flex min-h-0 flex-1 flex-col", compact ? "px-2 py-3" : "px-3 py-3")}>
        {/* Brand header */}
        <div className="mb-4 flex items-center justify-between px-1.5">
          <Link
            to="/dashboard"
            className={cn(
              "group flex min-w-0 items-center gap-2.5 rounded-xl focus-visible:outline-2",
              compact && "mx-auto",
            )}
            title="Repozen Dashboard"
          >
            <span className="relative shrink-0">
              <span
                aria-hidden="true"
                className="pointer-events-none absolute -inset-1 rounded-2xl opacity-45 blur-md transition-opacity group-hover:opacity-75"
                style={{
                  background: "linear-gradient(135deg, var(--accent-bright), var(--cyan))",
                }}
              />
              <img
                src="/repozen-mark.svg"
                alt=""
                aria-hidden="true"
                className="relative h-8 w-8 rounded-[10px]"
              />
            </span>
            {!compact && (
              <div className="min-w-0 leading-tight">
                <div className="truncate text-[14.5px] font-semibold tracking-[-0.025em] text-[var(--text-primary)]">
                  Repozen
                </div>
                <div className="truncate text-[9.5px] font-semibold uppercase tracking-[0.12em] text-[var(--text-faint)]">
                  Midnight Intelligence
                </div>
              </div>
            )}
          </Link>
          {mobile && (
            <button
              type="button"
              className="rounded-lg p-1.5 text-[var(--text-muted)] transition-colors hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)] lg:hidden"
              onClick={() => setSidebarOpen(false)}
              aria-label="Close navigation"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* Workspace selector */}
        {!compact ? (
          <div className="mb-4">
            <DropdownMenu
              align="left"
              ariaLabel="Select workspace"
              trigger={({ open, toggle }) => (
                <button
                  type="button"
                  onClick={toggle}
                  aria-expanded={open}
                  aria-label="Select active workspace"
                  className="flex w-full cursor-pointer items-center justify-between gap-2 rounded-[11px] border border-[var(--border-default)] bg-[var(--bg-inset)]/70 px-2.5 py-2 text-left transition-all hover:border-[var(--accent-border)] hover:bg-[var(--bg-subtle)]/70"
                >
                  <div className="flex min-w-0 items-center gap-2.5">
                    <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-lg border border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[10.5px] font-bold text-[var(--accent-text)]">
                      {(activeWorkspace?.name || "W").slice(0, 1).toUpperCase()}
                    </span>
                    <div className="min-w-0">
                      <div className="truncate text-xs font-semibold text-[var(--text-primary)]">
                        {activeWorkspace?.name || "Select workspace"}
                      </div>
                      <div className="truncate text-[10px] capitalize text-[var(--text-faint)]">
                        {activeWorkspace?.role || "no role"}
                      </div>
                    </div>
                  </div>
                  <ChevronsUpDown className="h-3.5 w-3.5 shrink-0 text-[var(--text-faint)]" />
                </button>
              )}
            >
              {(close) => (
                <div className="w-[216px] space-y-0.5">
                  <div className="px-2 py-1 text-[10px] font-semibold uppercase tracking-wider text-[var(--text-faint)]">
                    Workspaces
                  </div>
                  {workspaces.map((w) => {
                    const selected = w.id === activeWorkspace?.id;
                    return (
                      <button
                        key={w.id}
                        type="button"
                        role="menuitem"
                        onClick={() => {
                          handleWorkspaceSwitch(w.id);
                          close();
                        }}
                        className={cn(
                          "flex w-full cursor-pointer items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-xs transition-colors",
                          selected
                            ? "bg-[var(--accent-subtle)] font-medium text-[var(--text-primary)]"
                            : "text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]",
                        )}
                      >
                        <div className="min-w-0">
                          <div className="truncate">{w.name}</div>
                          <div className="text-[10px] capitalize text-[var(--text-faint)]">
                            {w.role}
                          </div>
                        </div>
                        {selected && (
                          <Check className="h-3.5 w-3.5 shrink-0 text-[var(--accent-text)]" />
                        )}
                      </button>
                    );
                  })}
                  <div className="my-1 border-t border-[var(--border-subtle)]" />
                  <button
                    type="button"
                    role="menuitem"
                    onClick={() => {
                      close();
                      setCreateWsOpen(true);
                    }}
                    className="flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs font-medium text-[var(--accent-text)] hover:bg-[var(--accent-subtle)]"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    <span>New workspace</span>
                  </button>
                </div>
              )}
            </DropdownMenu>
          </div>
        ) : (
          <div className="mb-3 flex justify-center">
            <button
              type="button"
              onClick={() => setPaletteOpen(true)}
              title={activeWorkspace ? `Workspace: ${activeWorkspace.name} (Click to switch)` : "Select workspace"}
              aria-label="Switch workspace"
              className="flex h-8 w-8 cursor-pointer items-center justify-center rounded-md border border-[var(--border-default)] bg-[var(--accent-subtle)] text-xs font-bold text-[var(--accent-text)] hover:border-[var(--border-strong)]"
            >
              {(activeWorkspace?.name || "W").slice(0, 1).toUpperCase()}
            </button>
          </div>
        )}

        {/* Navigation groups */}
        <nav aria-label="Main navigation" className="flex-1 space-y-5 overflow-y-auto pt-1">
          {NAV_GROUPS.map((group) => (
            <div key={group.label} className="space-y-1">
              {!compact && (
                <div className="rz-eyebrow mb-1.5 px-2.5">
                  {group.label}
                </div>
              )}
              {group.items.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  title={compact ? label : undefined}
                  aria-label={compact ? label : undefined}
                  onClick={() => setSidebarOpen(false)}
                  className={({ isActive }) =>
                    cn(
                      "group relative flex items-center rounded-[10px] text-[13px] font-medium transition-all duration-150",
                      compact ? "mx-auto h-10 w-10 justify-center" : "gap-2.5 px-2.5 py-2",
                      isActive
                        ? "rz-nav-active text-[var(--text-primary)]"
                        : "border border-transparent text-[var(--text-muted)] hover:border-[var(--border-subtle)] hover:bg-[var(--bg-subtle)]/55 hover:text-[var(--text-primary)]",
                    )
                  }
                >
                  {({ isActive }) => (
                    <>
                      {isActive && !compact && (
                        <span
                          aria-hidden="true"
                          className="absolute left-[3px] top-2.5 bottom-2.5 w-[2.5px] rounded-full"
                          style={{
                            background:
                              "linear-gradient(180deg, var(--accent-bright) 0%, var(--cyan) 100%)",
                          }}
                        />
                      )}
                      <Icon
                        className={cn(
                          "h-4 w-4 shrink-0 transition-colors",
                          isActive
                            ? "text-[var(--accent-text)]"
                            : "text-[var(--text-faint)] group-hover:text-[var(--text-secondary)]",
                        )}
                        aria-hidden="true"
                      />
                      {!compact && <span className="truncate">{label}</span>}
                    </>
                  )}
                </NavLink>
              ))}
            </div>
          ))}
        </nav>
      </div>

      {/* Footer: user card + collapse toggle */}
      <div
        className={cn(
          "border-t border-[var(--border-subtle)]",
          compact ? "space-y-2 p-2" : "space-y-2 p-3",
        )}
      >
        {!mobile && (
          <button
            type="button"
            onClick={toggleSidebarCollapsed}
            title={compact ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={compact ? "Expand sidebar" : "Collapse sidebar"}
            className={cn(
              "flex w-full cursor-pointer items-center rounded-md text-xs text-[var(--text-muted)] transition-colors hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
              compact ? "h-8 justify-center" : "gap-2 px-2 py-1.5",
            )}
          >
            {compact ? (
              <PanelLeftOpen className="h-4 w-4" aria-hidden="true" />
            ) : (
              <>
                <PanelLeftClose className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Collapse sidebar</span>
              </>
            )}
          </button>
        )}

        {!compact && (
          <div className="flex items-center gap-2.5 rounded-[11px] border border-[var(--border-subtle)] bg-[var(--bg-inset)]/65 px-2.5 py-2">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[10.5px] font-semibold text-[var(--accent-text)]">
              {userInitials}
            </span>
            <div className="min-w-0 flex-1">
              <p className="truncate text-xs font-medium text-[var(--text-primary)]">
                {user?.name || user?.email}
              </p>
              <p className="truncate text-[10.5px] text-[var(--text-faint)]">{user?.email}</p>
            </div>
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="rz-atmosphere flex min-h-screen text-[var(--text-primary)]">
      {/* Desktop floating liquid-glass sidebar rail */}
      <div className="hidden lg:sticky lg:top-0 lg:block lg:h-screen lg:shrink-0 lg:p-3 lg:pr-0">
        <aside
          className={cn(
            "rz-glass-floating flex h-full flex-col overflow-hidden rounded-[18px] transition-[width] duration-200",
            sidebarCollapsed ? "w-[68px]" : "w-[244px]",
          )}
        >
          <div aria-hidden="true" className="rz-rim-line w-full shrink-0" />
          <div className="min-h-0 flex-1">{renderSidebar(sidebarCollapsed)}</div>
        </aside>
      </div>

      {/* Mobile slide-over glass drawer */}
      {sidebarOpen && (
        <div className="rz-fade-in fixed inset-0 z-50 flex lg:hidden">
          <div
            className="fixed inset-0 bg-[var(--bg-overlay)] backdrop-blur-sm"
            onClick={() => setSidebarOpen(false)}
          />
          <aside className="rz-slide-in-left rz-glass-modal relative z-10 flex h-full w-[272px] max-w-[85vw] flex-col overflow-hidden rounded-r-[20px]">
            <div aria-hidden="true" className="rz-rim-line w-full shrink-0" />
            <div className="min-h-0 flex-1">{renderSidebar(false, true)}</div>
          </aside>
        </div>
      )}

      {/* Main layout column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="sticky top-0 z-30 px-3 pt-3 sm:px-5 lg:px-6">
          <header className="rz-glass-floating flex h-[54px] items-center justify-between gap-3 rounded-[14px] px-3.5 sm:px-4">
            {/* Left: mobile menu + breadcrumb context */}
            <div className="flex min-w-0 items-center gap-2.5">
              <button
                type="button"
                onClick={() => setSidebarOpen(true)}
                aria-label="Open navigation"
                className="rounded-lg p-1.5 text-[var(--text-muted)] transition-colors hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)] lg:hidden"
              >
                <Menu className="h-5 w-5" />
              </button>

              <div className="flex min-w-0 items-center gap-2 text-xs">
                <span className="hidden h-1.5 w-1.5 shrink-0 rounded-full bg-[var(--cyan)] sm:inline-block" aria-hidden="true" />
                <span className="hidden truncate text-[var(--text-muted)] sm:inline">
                  {activeWorkspace ? activeWorkspace.name : "Workspace"}
                </span>
                <span className="hidden text-[var(--text-faint)] sm:inline" aria-hidden="true">
                  /
                </span>
                <span className="truncate text-[13px] font-semibold tracking-[-0.01em] text-[var(--text-primary)]">
                  {currentPageLabel}
                </span>
              </div>
            </div>

            {/* Right: Command palette, Theme, Notifications, Profile */}
            <div className="flex shrink-0 items-center gap-1.5">
              <button
                type="button"
                onClick={() => setPaletteOpen(true)}
                aria-label="Open command palette"
                className="hidden h-8 cursor-pointer items-center gap-2 rounded-[9px] border border-[var(--border-default)] bg-[var(--bg-inset)]/75 px-3 text-xs text-[var(--text-muted)] transition-all hover:border-[var(--accent-border)] hover:text-[var(--text-primary)] md:inline-flex"
              >
                <Command className="h-3.5 w-3.5 text-[var(--accent-text)]" aria-hidden="true" />
                <span>Jump to...</span>
                <kbd className="rounded border border-[var(--border-default)] bg-[var(--bg-surface)] px-1.5 py-0.25 font-mono text-[10px] font-medium text-[var(--text-faint)]">
                  ⌘K
                </kbd>
              </button>

              <button
                type="button"
                onClick={toggleTheme}
                aria-label="Toggle color theme"
                title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
                className="inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-[9px] border border-[var(--border-default)] bg-[var(--bg-surface)]/75 px-2.5 text-xs font-medium text-[var(--text-secondary)] transition-all hover:border-[var(--border-strong)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
              >
                {theme === "dark" ? (
                  <Sun className="h-3.5 w-3.5 text-[var(--warning-text)]" aria-hidden="true" />
                ) : (
                  <Moon className="h-3.5 w-3.5 text-[var(--accent-text)]" aria-hidden="true" />
                )}
                <span className="hidden sm:inline">{theme === "dark" ? "Light" : "Dark"}</span>
                <span className="sr-only sm:hidden">{theme === "dark" ? "Light" : "Dark"}</span>
              </button>

              {/* Notification center */}
              <div ref={notifContainerRef} className="relative">
                <button
                  id="notifications-trigger"
                  type="button"
                  onClick={() => setNotifOpen((prev) => !prev)}
                  aria-label={
                    unreadCount > 0 ? `Notifications, ${unreadCount} unread` : "Notifications"
                  }
                  aria-expanded={notifOpen}
                  aria-controls="notification-panel"
                  className="relative flex h-8 w-8 cursor-pointer items-center justify-center rounded-[9px] border border-[var(--border-default)] bg-[var(--bg-surface)]/75 text-[var(--text-secondary)] transition-all hover:border-[var(--border-strong)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                >
                  <Bell className="h-4 w-4" aria-hidden="true" />
                  {unreadCount > 0 && (
                    <span className="tabular-nums absolute -top-1.5 -right-1.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-[var(--danger)] px-1 text-[10px] font-bold text-white shadow-xs">
                      {unreadCount > 99 ? "99+" : unreadCount}
                    </span>
                  )}
                </button>

                <section
                  id="notification-panel"
                  aria-label="Notifications"
                  hidden={!notifOpen}
                  className="rz-scale-in rz-glass-modal absolute top-11 right-0 z-40 w-[min(23rem,calc(100vw-2rem))] overflow-hidden rounded-[14px]"
                >
                  <div aria-hidden="true" className="rz-rim-line w-full" />
                <div className="flex items-center justify-between border-b border-[var(--border-subtle)] px-3.5 py-2.5">
                  <div className="flex items-center gap-2">
                    <h2 className="text-xs font-semibold text-[var(--text-primary)]">
                      Notifications
                    </h2>
                    {unreadCount > 0 && (
                      <span className="tabular-nums rounded-full bg-[var(--accent-subtle)] px-1.5 py-0.25 text-[10px] font-semibold text-[var(--accent-text)]">
                        {unreadCount > 99 ? "99+" : unreadCount} unread
                      </span>
                    )}
                  </div>
                  {unreadCount > 0 && (
                    <button
                      type="button"
                      onClick={() => markAllRead.mutate()}
                      disabled={markAllRead.isPending}
                      className="cursor-pointer text-[11px] font-medium text-[var(--accent-text)] hover:underline disabled:opacity-50"
                    >
                      {markAllRead.isPending ? "Marking..." : "Mark all read"}
                    </button>
                  )}
                </div>

                {notificationActionError && (
                  <p
                    className="border-b border-[var(--danger-border)] bg-[var(--danger-subtle)] px-3.5 py-2 text-xs text-[var(--danger-text)]"
                    role="alert"
                  >
                    {notificationActionError}
                  </p>
                )}

                <div className="max-h-80 divide-y divide-[var(--border-subtle)] overflow-y-auto">
                  {notificationsError ? (
                    <div className="p-4 text-center">
                      <p className="text-xs text-[var(--danger-text)]" role="alert">
                        Could not load notifications.
                      </p>
                      <button
                        type="button"
                        onClick={() => void refetchNotifications()}
                        className="mt-1.5 cursor-pointer text-xs font-medium text-[var(--accent-text)] hover:underline"
                      >
                        Try again
                      </button>
                    </div>
                  ) : notificationsLoading ? (
                    <p
                      className="py-8 text-center text-xs text-[var(--text-muted)]"
                      role="status"
                    >
                      Loading notifications...
                    </p>
                  ) : (notifData?.items || []).length === 0 ? (
                    <div className="px-4 py-8 text-center">
                      <Bell className="mx-auto mb-2 h-5 w-5 text-[var(--text-faint)]" />
                      <p className="text-xs font-medium text-[var(--text-secondary)]">
                        All caught up
                      </p>
                      <p className="mt-0.5 text-[11px] text-[var(--text-faint)]">
                        New findings and scan alerts will appear here.
                      </p>
                    </div>
                  ) : (
                    (notifData?.items || []).map((item) => (
                      <div
                        key={item.id}
                        className={cn(
                          "px-3.5 py-2.5 text-xs transition-colors",
                          item.read_at
                            ? "opacity-70 hover:bg-[var(--bg-subtle)]"
                            : "bg-[var(--accent-subtle)]/40 hover:bg-[var(--accent-subtle)]/70",
                        )}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0 flex-1">
                            {item.link && item.link.startsWith("/") ? (
                              <Link
                                to={item.link}
                                onClick={() => setNotifOpen(false)}
                                className="font-medium text-[var(--text-primary)] hover:text-[var(--accent-text)] hover:underline"
                              >
                                {item.title}
                              </Link>
                            ) : (
                              <span className="font-medium text-[var(--text-primary)]">
                                {item.title}
                              </span>
                            )}
                          </div>
                          {!item.read_at && (
                            <button
                              type="button"
                              onClick={() => markRead.mutate(item.id)}
                              disabled={markRead.isPending}
                              className="shrink-0 cursor-pointer rounded px-1.5 py-0.5 text-[10px] font-semibold text-[var(--accent-text)] hover:bg-[var(--accent-subtle)]"
                            >
                              Read
                            </button>
                          )}
                        </div>
                        <p className="mt-0.5 text-[11px] leading-relaxed text-[var(--text-muted)]">
                          {item.body}
                        </p>
                        <p className="mt-1 text-[10px] text-[var(--text-faint)]">
                          {formatRelativeTime(item.created_at)}
                        </p>
                      </div>
                    ))
                  )}
                </div>
              </section>
            </div>

              {/* User profile menu */}
              <DropdownMenu
                ariaLabel="Account menu"
                trigger={({ open, toggle }) => (
                  <button
                    type="button"
                    onClick={toggle}
                    aria-expanded={open}
                    aria-label="Open account menu"
                    className="flex h-8 cursor-pointer items-center gap-2 rounded-[9px] border border-[var(--border-default)] bg-[var(--bg-surface)]/75 px-1.5 pr-2.5 text-xs transition-all hover:border-[var(--border-strong)] hover:bg-[var(--bg-subtle)]"
                  >
                    <span className="flex h-5 w-5 items-center justify-center rounded-full border border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[10px] font-semibold text-[var(--accent-text)]">
                      {userInitials}
                    </span>
                    <span className="hidden max-w-[110px] truncate font-medium text-[var(--text-secondary)] sm:inline">
                      {user?.name || user?.email?.split("@")[0] || "Account"}
                    </span>
                  </button>
                )}
              >
              {(close) => (
                <div className="w-[220px]">
                  <div className="border-b border-[var(--border-subtle)] px-2.5 py-2">
                    <p className="truncate text-xs font-semibold text-[var(--text-primary)]">
                      {user?.name || "User"}
                    </p>
                    <p className="truncate text-[11px] text-[var(--text-muted)]">{user?.email}</p>
                    {activeWorkspace && (
                      <p className="mt-1 inline-flex rounded bg-[var(--bg-subtle)] px-1.5 py-0.5 text-[10px] font-medium capitalize text-[var(--text-secondary)]">
                        {activeWorkspace.role} · {activeWorkspace.name}
                      </p>
                    )}
                  </div>
                  <div className="p-1">
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        close();
                        navigate("/settings?tab=account");
                      }}
                      className="flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                    >
                      <UserIcon className="h-3.5 w-3.5" />
                      <span>Account &amp; Sessions</span>
                    </button>
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        close();
                        setCreateWsOpen(true);
                      }}
                      className="flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                    >
                      <Plus className="h-3.5 w-3.5" />
                      <span>Create Workspace</span>
                    </button>
                    <div className="my-1 border-t border-[var(--border-subtle)]" />
                    <button
                      type="button"
                      role="menuitem"
                      onClick={() => {
                        close();
                        void logout().then(() => navigate("/login"));
                      }}
                      className="flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-xs text-[var(--danger-text)] hover:bg-[var(--danger-subtle)]"
                    >
                      <LogOut className="h-3.5 w-3.5" />
                      <span>Sign out</span>
                    </button>
                  </div>
                </div>
              )}
            </DropdownMenu>
            </div>
          </header>
        </div>

        <main className="rz-panel-enter mx-auto w-full max-w-[1440px] flex-1 px-3 py-5 sm:px-5 lg:px-6 lg:py-6">
          <Outlet />
        </main>
      </div>

      {/* Create Workspace Modal */}
      <Modal
        open={createWsOpen}
        onClose={() => {
          setCreateWsOpen(false);
          setWsError("");
        }}
        title="Create Workspace"
        description="Isolate repositories, scans, policies, and findings for a team or product."
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createWorkspace.mutate();
          }}
          className="space-y-4"
        >
          {wsError && (
            <p
              className="rounded-md border border-[var(--danger-border)] bg-[var(--danger-subtle)] px-3 py-2 text-xs text-[var(--danger-text)]"
              role="alert"
            >
              {wsError}
            </p>
          )}
          <FormField label="Workspace name" htmlFor="ws-name-input" required>
            <Input
              id="ws-name-input"
              required
              minLength={2}
              value={wsName}
              onChange={(e) => setWsName(e.target.value)}
              placeholder="Platform Security"
            />
          </FormField>
          <FormField
            label="Description"
            htmlFor="ws-desc-input"
            hint="Optional context visible to workspace members."
          >
            <Textarea
              id="ws-desc-input"
              rows={2}
              value={wsDesc}
              onChange={(e) => setWsDesc(e.target.value)}
              placeholder="Repositories and findings for core services"
            />
          </FormField>
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => setCreateWsOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={createWorkspace.isPending}>
              {createWorkspace.isPending ? "Creating..." : "Create"}
            </Button>
          </div>
        </form>
      </Modal>

      {/* Command Palette */}
      <CommandPalette
        open={paletteOpen}
        onClose={() => setPaletteOpen(false)}
        workspaces={workspaces}
        activeWorkspaceId={activeWorkspace?.id || ""}
        repositories={reposForPaletteQuery.data?.items || []}
        theme={theme}
        onSelectWorkspace={handleWorkspaceSwitch}
        onToggleTheme={toggleTheme}
        onToggleSidebar={toggleSidebarCollapsed}
      />
    </div>
  );
}
