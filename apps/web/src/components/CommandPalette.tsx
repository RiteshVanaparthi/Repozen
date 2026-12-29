import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Bot,
  CornerDownLeft,
  FileBarChart2,
  FolderGit2,
  Layers,
  LayoutDashboard,
  Moon,
  PanelLeft,
  Search,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sun,
} from "lucide-react";
import type { Repository, WorkspaceBrief } from "../types/api";
import { cn } from "../lib/utils";

interface CommandItem {
  id: string;
  group: string;
  label: string;
  subtitle?: string;
  icon: React.ReactNode;
  keywords?: string;
  onSelect: () => void;
}

export function CommandPalette({
  open,
  onClose,
  workspaces,
  activeWorkspaceId,
  repositories,
  theme,
  onSelectWorkspace,
  onToggleTheme,
  onToggleSidebar,
}: {
  open: boolean;
  onClose: () => void;
  workspaces: WorkspaceBrief[];
  activeWorkspaceId: string;
  repositories: Repository[];
  theme: "dark" | "light";
  onSelectWorkspace: (id: string) => void;
  onToggleTheme: () => void;
  onToggleSidebar: () => void;
}) {
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (open) {
      setQuery("");
      setActiveIndex(0);
      window.requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [open]);

  const items = useMemo<CommandItem[]>(() => {
    const go = (path: string) => () => {
      navigate(path);
      onClose();
    };
    const base: CommandItem[] = [
      {
        id: "nav-dashboard",
        group: "Navigate",
        label: "Dashboard",
        subtitle: "Workspace overview & security posture",
        icon: <LayoutDashboard className="h-4 w-4" />,
        keywords: "home overview metrics charts",
        onSelect: go("/dashboard"),
      },
      {
        id: "nav-repositories",
        group: "Navigate",
        label: "Repositories",
        subtitle: "Browse, connect, or upload repositories",
        icon: <FolderGit2 className="h-4 w-4" />,
        keywords: "repos zip github code",
        onSelect: go("/repositories"),
      },
      {
        id: "nav-findings",
        group: "Navigate",
        label: "Findings Inbox",
        subtitle: "Triage vulnerabilities, secrets, and SAST alerts",
        icon: <ShieldAlert className="h-4 w-4" />,
        keywords: "vulns alerts triage security",
        onSelect: go("/findings"),
      },
      {
        id: "nav-assistant",
        group: "Navigate",
        label: "AI Assistant",
        subtitle: "Grounded Q&A with commit-pinned citations",
        icon: <Bot className="h-4 w-4" />,
        keywords: "ask explain chat ai",
        onSelect: go("/assistant"),
      },
      {
        id: "nav-reports",
        group: "Navigate",
        label: "Reports & Exports",
        subtitle: "Export SARIF, JSON, CSV, HTML, or PDF reports",
        icon: <FileBarChart2 className="h-4 w-4" />,
        keywords: "download export sarif pdf csv",
        onSelect: go("/reports"),
      },
      {
        id: "nav-settings",
        group: "Navigate",
        label: "Settings",
        subtitle: "Scanners, security policy, members, GitHub & AI",
        icon: <Settings className="h-4 w-4" />,
        keywords: "preferences members audit policy",
        onSelect: go("/settings"),
      },
      {
        id: "nav-settings-policy",
        group: "Navigate",
        label: "Security Policy Settings",
        subtitle: "Severity threshold, licenses, required scanners",
        icon: <ShieldCheck className="h-4 w-4" />,
        keywords: "policy gate license threshold",
        onSelect: go("/settings?tab=policy"),
      },
    ];

    for (const repo of repositories.slice(0, 12)) {
      base.push({
        id: `repo-${repo.id}`,
        group: "Repositories",
        label: repo.full_name,
        subtitle: `${repo.provider} · ${repo.default_branch} · ${repo.status}`,
        icon: <FolderGit2 className="h-4 w-4" />,
        keywords: `repo code ${repo.name} ${repo.owner}`,
        onSelect: go(`/repositories/${repo.id}`),
      });
    }

    for (const ws of workspaces) {
      if (ws.id === activeWorkspaceId) continue;
      base.push({
        id: `ws-${ws.id}`,
        group: "Switch Workspace",
        label: ws.name,
        subtitle: `Role: ${ws.role}`,
        icon: <Layers className="h-4 w-4" />,
        keywords: `workspace switch ${ws.slug}`,
        onSelect: () => {
          onSelectWorkspace(ws.id);
          onClose();
        },
      });
    }

    base.push(
      {
        id: "act-theme",
        group: "Actions",
        label: theme === "dark" ? "Switch to Light Theme" : "Switch to Dark Theme",
        subtitle: "Update interface color theme",
        icon: theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />,
        keywords: "theme dark light mode appearance",
        onSelect: () => {
          onToggleTheme();
          onClose();
        },
      },
      {
        id: "act-sidebar",
        group: "Actions",
        label: "Toggle Compact Sidebar",
        subtitle: "Expand or collapse desktop navigation rail",
        icon: <PanelLeft className="h-4 w-4" />,
        keywords: "sidebar collapse expand navigation",
        onSelect: () => {
          onToggleSidebar();
          onClose();
        },
      },
    );
    return base;
  }, [
    navigate,
    onClose,
    repositories,
    workspaces,
    activeWorkspaceId,
    theme,
    onSelectWorkspace,
    onToggleTheme,
    onToggleSidebar,
  ]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter(
      (item) =>
        item.label.toLowerCase().includes(q) ||
        (item.subtitle || "").toLowerCase().includes(q) ||
        (item.keywords || "").toLowerCase().includes(q) ||
        item.group.toLowerCase().includes(q),
    );
  }, [items, query]);

  useEffect(() => {
    setActiveIndex(0);
  }, [query]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIndex((i) => (filtered.length ? (i + 1) % filtered.length : 0));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIndex((i) =>
          filtered.length ? (i - 1 + filtered.length) % filtered.length : 0,
        );
      } else if (e.key === "Enter" && filtered[activeIndex]) {
        e.preventDefault();
        filtered[activeIndex].onSelect();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, filtered, activeIndex, onClose]);

  if (!open) return null;

  const groups: Array<{ name: string; entries: Array<{ item: CommandItem; flatIndex: number }> }> = [];
  filtered.forEach((item, flatIndex) => {
    const existing = groups.find((g) => g.name === item.group);
    if (existing) existing.entries.push({ item, flatIndex });
    else groups.push({ name: item.group, entries: [{ item, flatIndex }] });
  });

  return (
    <div
      className="rz-fade-in fixed inset-0 z-[70] flex items-start justify-center bg-[var(--bg-overlay)] px-4 pt-[12vh] backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="rz-scale-in rz-glass-modal w-full max-w-xl overflow-hidden rounded-[18px]">
        <div aria-hidden="true" className="rz-rim-line w-full" />
        <div className="flex items-center gap-3 border-b border-[var(--border-subtle)] px-4 py-3.5">
          <Search className="h-4 w-4 shrink-0 text-[var(--accent-text)]" aria-hidden="true" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump to page, repository, workspace, or action..."
            aria-label="Filter commands"
            className="w-full bg-transparent text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-faint)] focus:outline-none"
          />
          <kbd className="hidden rounded-md border border-[var(--border-default)] bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono text-[10px] font-medium text-[var(--text-muted)] sm:inline-block">
            ESC
          </kbd>
        </div>

        <div className="max-h-[380px] overflow-y-auto p-2">
          {filtered.length === 0 ? (
            <p className="px-3 py-10 text-center text-xs text-[var(--text-muted)]">
              No matching pages, repositories, or actions.
            </p>
          ) : (
            groups.map((group) => (
              <div key={group.name} className="mb-2 last:mb-0">
                <div className="rz-eyebrow px-2.5 py-1.5">{group.name}</div>
                {group.entries.map(({ item, flatIndex }) => {
                  const active = flatIndex === activeIndex;
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onMouseEnter={() => setActiveIndex(flatIndex)}
                      onClick={item.onSelect}
                      className={cn(
                        "flex w-full cursor-pointer items-center justify-between gap-3 rounded-[10px] border px-3 py-2.5 text-left transition-all duration-150",
                        active
                          ? "rz-nav-active text-[var(--text-primary)]"
                          : "border-transparent text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]/70",
                      )}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <span
                          className={cn(
                            "flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border transition-colors",
                            active
                              ? "border-[var(--accent-border)] bg-[var(--accent-subtle)] text-[var(--accent-text)]"
                              : "border-[var(--border-subtle)] bg-[var(--bg-inset)] text-[var(--text-muted)]",
                          )}
                        >
                          {item.icon}
                        </span>
                        <div className="min-w-0">
                          <div className="truncate text-[13px] font-medium">{item.label}</div>
                          {item.subtitle && (
                            <div className="truncate text-[11px] text-[var(--text-muted)]">
                              {item.subtitle}
                            </div>
                          )}
                        </div>
                      </div>
                      {active && (
                        <CornerDownLeft
                          className="h-3.5 w-3.5 shrink-0 text-[var(--accent-text)]"
                          aria-hidden="true"
                        />
                      )}
                    </button>
                  );
                })}
              </div>
            ))
          )}
        </div>

        <div className="flex items-center justify-between border-t border-[var(--border-subtle)] bg-[var(--bg-inset)]/70 px-4 py-2.5 text-[11px] text-[var(--text-faint)]">
          <span>Use ↑↓ to navigate · Enter to open</span>
          <span className="font-mono">Ctrl/⌘ K</span>
        </div>
      </div>
    </div>
  );
}
