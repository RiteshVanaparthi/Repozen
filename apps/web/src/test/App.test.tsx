import React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { AuthProvider } from "../lib/auth";
import { AppRoutes } from "../App";
import { AppShell } from "../components/AppShell";
import { DashboardPage } from "../pages/DashboardPage";
import { FindingsPage } from "../pages/FindingsPage";
import { FindingDetailPage } from "../pages/FindingDetailPage";
import { RepositoriesPage } from "../pages/RepositoriesPage";
import { AIAssistantPage } from "../pages/AIAssistantPage";
import { SettingsPage } from "../pages/SettingsPage";
import { ErrorBanner, PermissionDeniedBanner } from "../components/ui";
import { ApiRequestError, apiFetch } from "../lib/api";

function renderWithRouter(ui: React.ReactNode, initialEntries = ["/"]) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <AuthProvider>
        <MemoryRouter initialEntries={initialEntries}>{ui}</MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

describe("Repozen Frontend Component Suite", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    localStorage.clear();
  });

  it("toggles and persists the selected color theme", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        if (String(input).endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [], unread: 0 }), { status: 200 });
      }),
    );

    renderWithRouter(<AppShell />);
    const toggle = await screen.findByRole("button", { name: "Toggle color theme" });
    expect(document.documentElement).toHaveClass("dark");

    await userEvent.click(toggle);
    await waitFor(() => expect(document.documentElement).not.toHaveClass("dark"));
    expect(toggle).toHaveTextContent("Dark");
    expect(localStorage.getItem("repozen_theme")).toBe("light");

    await userEvent.click(toggle);
    await waitFor(() => expect(document.documentElement).toHaveClass("dark"));
    expect(localStorage.getItem("repozen_theme")).toBe("dark");
  });

  it("redirects unauthenticated users to login and allows sign in", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
      const url = String(input);
      if (url.endsWith("/auth/me")) {
        return new Response(
          JSON.stringify({ error: { code: "unauthorized", message: "Auth required" } }),
          { status: 401 },
        );
      }
      if (url.endsWith("/auth/login")) {
        return new Response(
          JSON.stringify({
            user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01T00:00:00Z" },
            workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
            csrf_token: "csrf-123",
          }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ items: [] }), { status: 200 });
    });
    vi.stubGlobal("fetch", fetchMock);

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={["/dashboard"]}>
            <AppRoutes />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText(/Sign in to Repozen/i)).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText(/Email address/i), "dev@example.com");
    await userEvent.type(screen.getByLabelText(/Password/i), "CorrectHorseBattery9");
    await userEvent.click(screen.getByRole("button", { name: /Sign in/i }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/auth/login",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("renders dashboard persisted stats and accessible table toggle", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/findings/stats")) {
          return new Response(
            JSON.stringify({
              total: 4,
              active: 3,
              fixable: 1,
              by_severity: { critical: 1, high: 2 },
              by_status: { open: 3, fixed: 1 },
              by_category: { secret: 1, sast: 2 },
              by_scanner: { gitleaks: 1 },
              by_repository: [{ repository_id: "r1", repository_name: "core/api", findings: 3 }],
              mean_time_to_fix_hours: 4.5,
            }),
            { status: 200 },
          );
        }
        if (url.includes("/repositories")) {
          return new Response(
            JSON.stringify({ items: [{ id: "r1", full_name: "core/api", status: "ready", languages: {} }] }),
            { status: 200 },
          );
        }
        if (url.endsWith("/jobs/job-failed/retry")) {
          return new Response(
            JSON.stringify({
              id: "job-retry",
              type: "run_scan",
              status: "queued",
              progress: 0,
              message: "Retry queued",
              error: null,
              cancel_requested: false,
              created_at: "2026-01-01Z",
              started_at: null,
              finished_at: null,
              result: {},
              retry_of: "job-failed",
            }),
            { status: 202 },
          );
        }
        if (url.includes("/workspaces/w1/jobs")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: "job-failed",
                  type: "run_scan",
                  status: "failed",
                  progress: 0,
                  message: "Failed",
                  error: "Temporary scanner failure",
                  cancel_requested: false,
                  created_at: "2026-01-01Z",
                  started_at: "2026-01-01Z",
                  finished_at: "2026-01-01Z",
                  result: {},
                },
              ],
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    renderWithRouter(<DashboardPage />);
    expect(await screen.findByText("Workspace Overview")).toBeInTheDocument();
    expect(screen.getByText("4.5h")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Security summary" })).toHaveTextContent(
      /1 critical.*2 high findings need attention/,
    );
    expect(screen.getByText("Review recommended")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: /Table view/i }));
    const severityTable = screen.getByRole("table");
    expect(severityTable).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /critical 1/i })).toBeInTheDocument();
    expect(screen.getByRole("row", { name: /high 2/i })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Chart view/i }));
    expect(screen.queryByRole("table")).not.toBeInTheDocument();

    await userEvent.click(await screen.findByRole("button", { name: "Retry run scan job" }));
    await waitFor(() => {
      expect(fetch).toHaveBeenCalledWith(
        "/api/v1/jobs/job-failed/retry",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("shows and retries trend failures without blocking the dashboard", async () => {
    let trendAttempts = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/findings/stats")) {
          return new Response(
            JSON.stringify({
              total: 0,
              active: 0,
              fixable: 0,
              by_severity: {},
              by_status: {},
              by_category: {},
              by_scanner: {},
              by_repository: [],
              mean_time_to_fix_hours: null,
            }),
            { status: 200 },
          );
        }
        if (url.includes("/repositories")) {
          return new Response(
            JSON.stringify({
              items: [
                { id: "r1", full_name: "core/api", status: "ready", languages: {} },
              ],
            }),
            { status: 200 },
          );
        }
        if (url.includes("/trends")) {
          trendAttempts += 1;
          if (trendAttempts === 1) {
            return new Response(
              JSON.stringify({
                error: { code: "upstream_error", message: "Trend service temporarily unavailable" },
              }),
              { status: 503 },
            );
          }
          return new Response(JSON.stringify({ items: [] }), { status: 200 });
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    renderWithRouter(<DashboardPage />);
    expect(await screen.findByText("Workspace Overview")).toBeInTheDocument();
    expect(await screen.findByText("Trend service temporarily unavailable")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => {
      expect(screen.queryByText("Trend service temporarily unavailable")).not.toBeInTheDocument();
    });
    expect(trendAttempts).toBe(2);
  });

  it("announces unread notifications and reports failed notification actions", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/notifications?page_size=15")) {
          return new Response(
            JSON.stringify({
              unread: 101,
              items: [
                {
                  id: "n1",
                  type: "scan",
                  title: "Scan completed",
                  body: "A scan found new issues.",
                  level: "info",
                  link: null,
                  read_at: null,
                  created_at: "2026-01-01Z",
                },
              ],
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/notifications/n1/read")) {
          return new Response(
            JSON.stringify({
              error: { code: "server_error", message: "Notification update failed" },
            }),
            { status: 500 },
          );
        }
        return new Response(JSON.stringify({}), { status: 200 });
      }),
    );

    renderWithRouter(<AppShell />);
    const trigger = await screen.findByRole("button", { name: "Notifications, 101 unread" });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText("99+")).toBeInTheDocument();

    await userEvent.click(trigger);
    expect(screen.getByRole("region", { name: "Notifications" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Read" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Notification update failed");

    await userEvent.keyboard("{Escape}");
    expect(trigger).toHaveFocus();
    expect(trigger).toHaveAttribute("aria-expanded", "false");
  });

  it("renders findings inbox and masked secret detail safely", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "viewer" }],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/workspaces/w1/findings?")) {
          return new Response(
            JSON.stringify({
              total: 1,
              items: [
                {
                  id: "f1",
                  repository_id: "r1",
                  repository_name: "core/api",
                  category: "secret",
                  scanner: "builtin-secrets",
                  rule_id: "repozen-aws-access-key",
                  title: "AWS access key ID exposed",
                  severity: "critical",
                  source_severity: "critical",
                  confidence: "high",
                  priority_score: 98,
                  priority_factors: [],
                  status: "open",
                  package_name: null,
                  package_version: null,
                  path: "settings.py",
                  start_line: 3,
                  fix_available: false,
                  fixed_version: null,
                  occurrence_count: 1,
                  assignee_id: null,
                  labels: [],
                  suppressed_until: null,
                  created_at: "2026-01-01Z",
                  updated_at: "2026-01-01Z",
                },
              ],
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/findings/f1")) {
          return new Response(
            JSON.stringify({
              id: "f1",
              repository_id: "r1",
              repository_name: "core/api",
              category: "secret",
              scanner: "builtin-secrets",
              rule_id: "repozen-aws-access-key",
              title: "AWS access key ID exposed",
              severity: "critical",
              source_severity: "critical",
              confidence: "high",
              priority_score: 98,
              priority_factors: [{ label: "Source severity: critical", delta: 85 }],
              status: "open",
              description: "Key exposed",
              remediation: "Rotate key",
              evidence: { path: "settings.py", start_line: 3, snippet: 'AWS_KEY = "AKIA************"' },
              references: [],
              comments: [],
              history: [],
              occurrences: [],
              suppressions: [],
              labels: [],
              occurrence_count: 1,
              fix_available: false,
              created_at: "2026-01-01Z",
              updated_at: "2026-01-01Z",
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    renderWithRouter(<FindingsPage />);
    expect(await screen.findByText("AWS access key ID exposed")).toBeInTheDocument();

    renderWithRouter(
      <Routes>
        <Route path="/findings/:id" element={<FindingDetailPage />} />
      </Routes>,
      ["/findings/f1"],
    );
    expect(await screen.findByText(/Secret values are masked and never logged/i)).toBeInTheDocument();
    expect(screen.getByText(/AKIA\*\*\*\*/)).toBeInTheDocument();
    expect(screen.getByText(/Viewer role has read-only access/i)).toBeInTheDocument();
  });

  it("renders AI privacy state and permission/error banners", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/ai/config")) {
          return new Response(
            JSON.stringify({
              provider: "disabled",
              base_url: null,
              model: null,
              external_enabled: false,
              disclosure_acknowledged: false,
              api_key_configured: false,
              available: false,
              reason: "AI assistance has not been configured for this workspace",
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    renderWithRouter(<AIAssistantPage />);
    expect(await screen.findByText(/Provider: disabled/i)).toBeInTheDocument();

    render(<ErrorBanner error={new ApiRequestError(403, "forbidden", "Admin role required")} />);
    expect(screen.getByText("Permission required")).toBeInTheDocument();
    render(<PermissionDeniedBanner message="Access denied" />);
    expect(screen.getByText("Access denied")).toBeInTheDocument();
  });

  it("keeps Ollama base URL read-only and managed by deployment in settings", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "owner@example.com", name: "Owner", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "csrf-owner",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/ai/config")) {
          return new Response(
            JSON.stringify({
              provider: "ollama",
              base_url: "http://ollama:11434",
              model: "llama3.1",
              external_enabled: false,
              disclosure_acknowledged: false,
              api_key_configured: false,
              available: true,
              reason: "",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/notifications/settings")) {
          return new Response(
            JSON.stringify({
              notify_severity: "high",
              email_enabled: false,
              smtp_configured: false,
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/workspaces/w1")) {
          return new Response(
            JSON.stringify({
              id: "w1",
              name: "Core",
              slug: "core",
              role: "owner",
              settings: { retention_days: 90, allow_external_ai: false },
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    renderWithRouter(<SettingsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "AI & Privacy" }));
    expect(
      await screen.findByText(/Configure the Ollama endpoint with REPOZEN_OLLAMA_BASE_URL/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/Base URL \(managed by deployment\)/i)).toBeInTheDocument();
  });

  it("displays commit-pinned citations and redacted payload preview in AI assistant", async () => {
    const commitSha = "abcdef1234567890abcdef1234567890abcdef12";
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "csrf-1",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/ai/config")) {
          return new Response(
            JSON.stringify({
              provider: "ollama",
              base_url: "http://ollama:11434",
              model: "llama3.1",
              external_enabled: false,
              disclosure_acknowledged: false,
              api_key_configured: false,
              available: true,
              reason: "",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/repositories") && !url.includes("/scans")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: "r1",
                  name: "demo",
                  full_name: "acme/demo",
                  status: "ready",
                  provider: "upload",
                  default_branch: "main",
                  visibility: "private",
                  created_at: "2026-01-01Z",
                },
              ],
            }),
            { status: 200 },
          );
        }
        if (url.includes("/ai/answer") && init?.method === "POST") {
          return new Response(
            JSON.stringify({
              answer: "Outbound payload preview generated.",
              provider: "ollama",
              model: "llama3.1",
              external: false,
              preview_only: true,
              insufficient_evidence: false,
              disclaimer: "AI output may be inaccurate.",
              outbound_payload: [{ role: "user", content: "token=[REDACTED]" }],
              citations: [
                {
                  id: "C1",
                  path: "src/auth.py",
                  language: "Python",
                  start_line: 10,
                  end_line: 18,
                  excerpt: "def login():\n    pass",
                  commit_sha: commitSha,
                },
              ],
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    renderWithRouter(<AIAssistantPage />);
    const repoSelect = await screen.findByRole("combobox");
    await userEvent.selectOptions(repoSelect, "r1");
    await userEvent.click(screen.getByLabelText(/Preview outbound payload only/i));
    await userEvent.type(
      screen.getByPlaceholderText(/Where is authentication handled/i),
      "How does login work?",
    );
    await userEvent.click(screen.getByRole("button", { name: /^Preview$/i }));

    expect(await screen.findByText("Redacted Outbound Payload Preview")).toBeInTheDocument();
    expect(screen.getByText(/\[C1\] src\/auth\.py:10-18/)).toBeInTheDocument();
    expect(screen.getByText(/abcdef123456/)).toBeInTheDocument();
    expect(screen.getByText(/\[REDACTED\]/)).toBeInTheDocument();
  });

  it("renders notification severity and SMTP status messaging on settings page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "owner@example.com", name: "Owner", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "csrf-owner",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/notifications/settings")) {
          return new Response(
            JSON.stringify({
              notify_severity: "critical",
              email_enabled: true,
              email_configured: true,
            }),
            { status: 200 },
          );
        }
        if (url.includes("/ai/config")) {
          return new Response(
            JSON.stringify({
              provider: "disabled",
              available: false,
              external_enabled: false,
              disclosure_acknowledged: false,
              api_key_configured: false,
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    renderWithRouter(<SettingsPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Notifications" }));
    expect(
      await screen.findByText(/Delivery is queued securely and retried automatically/i),
    ).toBeInTheDocument();
  });

  it("normalizes structured API error contracts on mutation requests", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      expect(init?.credentials).toBe("include");
      return new Response(
        JSON.stringify({
          error: {
            code: "invalid_ai_url",
            message: "External AI base URL must resolve to a public host",
          },
        }),
        { status: 400, headers: { "Content-Type": "application/json" } },
      );
    });
    vi.stubGlobal("fetch", fetchMock);

    await expect(
      apiFetch("/workspaces/w1/ai/config", {
        method: "PUT",
        body: JSON.stringify({ provider: "openai_compatible", base_url: "http://127.0.0.1" }),
      }),
    ).rejects.toMatchObject({
      status: 400,
      code: "invalid_ai_url",
    });
  });

  it("persists collapsible sidebar state and navigates via Ctrl+K command palette", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev User", created_at: "2026-01-01Z" },
              workspaces: [
                { id: "w1", name: "Core", slug: "core", role: "owner" },
                { id: "w2", name: "Platform", slug: "platform", role: "admin" },
              ],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [], unread: 0 }), { status: 200 });
      }),
    );

    renderWithRouter(
      <Routes>
        <Route element={<AppShell />}>
          <Route path="/dashboard" element={<div>Dashboard Body</div>} />
          <Route path="/reports" element={<div>Reports Body</div>} />
        </Route>
      </Routes>,
      ["/dashboard"],
    );

    const collapseBtn = await screen.findByRole("button", { name: "Collapse sidebar" });
    await userEvent.click(collapseBtn);
    expect(localStorage.getItem("repozen_sidebar_collapsed")).toBe("true");
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeInTheDocument();

    // Open command palette with Ctrl+K and navigate to Reports
    await userEvent.keyboard("{Control>}k{/Control}");
    expect(await screen.findByRole("dialog", { name: "Command palette" })).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("Filter commands"), "Reports");
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByText("Reports Body")).toBeInTheDocument();
  });

  it("switches workspaces via the workspace selector dropdown", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [
                { id: "w1", name: "Core", slug: "core", role: "owner" },
                { id: "w2", name: "Security", slug: "security", role: "admin" },
              ],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [], unread: 0 }), { status: 200 });
      }),
    );

    renderWithRouter(<AppShell />);
    const switcher = await screen.findByRole("button", { name: "Select active workspace" });
    await userEvent.click(switcher);
    await userEvent.click(await screen.findByRole("menuitem", { name: /Security/i }));
    await waitFor(() => expect(localStorage.getItem("repozen_workspace_id")).toBe("w2"));
  });

  it("filters, sorts, and shows empty state on repositories page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "dev@example.com", name: "Dev", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        if (url.includes("/repositories")) {
          return new Response(
            JSON.stringify({
              items: [
                {
                  id: "r1",
                  name: "api",
                  full_name: "acme/api",
                  provider: "github",
                  default_branch: "main",
                  status: "ready",
                  size_bytes: 2048,
                  open_findings: 2,
                  languages: { Python: { files: 12, bytes: 1800, percent: 100 } },
                  updated_at: "2026-12-01T00:00:00Z",
                },
                {
                  id: "r2",
                  name: "web",
                  full_name: "acme/web",
                  provider: "upload",
                  default_branch: "main",
                  status: "error",
                  size_bytes: 1024,
                  open_findings: 0,
                  languages: { TypeScript: { files: 8, bytes: 900, percent: 100 } },
                  updated_at: "2026-12-02T00:00:00Z",
                },
              ],
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    renderWithRouter(<RepositoriesPage />);
    expect(await screen.findByText("acme/api")).toBeInTheDocument();
    expect(screen.getByText("acme/web")).toBeInTheDocument();

    await userEvent.selectOptions(screen.getByLabelText("Filter by status"), "ready");
    expect(screen.getByText("acme/api")).toBeInTheDocument();
    expect(screen.queryByText("acme/web")).not.toBeInTheDocument();

    await userEvent.type(screen.getByLabelText("Filter repositories"), "nonexistent");
    expect(await screen.findByText("No matching repositories")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(screen.getByText("acme/web")).toBeInTheDocument();

    // Verify modal opens and closes on Escape
    await userEvent.click(screen.getByRole("button", { name: "Add repository" }));
    expect(await screen.findByRole("dialog", { name: "Add Repository" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByRole("dialog", { name: "Add Repository" })).not.toBeInTheDocument();
  });

  it("saves security policy settings and sends owner_id on finding suppression", async () => {
    const calls: Array<{ url: string; method?: string; body?: string }> = [];
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input);
        calls.push({ url, method: init?.method, body: typeof init?.body === "string" ? init.body : undefined });
        if (url.endsWith("/auth/me")) {
          return new Response(
            JSON.stringify({
              user: { id: "u1", email: "owner@example.com", name: "Owner", created_at: "2026-01-01Z" },
              workspaces: [{ id: "w1", name: "Core", slug: "core", role: "owner" }],
              csrf_token: "c1",
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/workspaces/w1")) {
          return new Response(
            JSON.stringify({ id: "w1", name: "Core", settings: { security_policy: {} } }),
            { status: 200 },
          );
        }
        if (url.endsWith("/workspaces/w1/settings")) {
          return new Response(JSON.stringify({}), { status: 200 });
        }
        if (url.endsWith("/workspaces/w1/assignees")) {
          return new Response(
            JSON.stringify({
              items: [{ id: "u1", email: "owner@example.com", name: "Owner", role: "owner" }],
            }),
            { status: 200 },
          );
        }
        if (url.endsWith("/findings/f1")) {
          return new Response(
            JSON.stringify({
              id: "f1",
              repository_id: "r1",
              repository_name: "core/api",
              category: "sast",
              scanner: "semgrep",
              rule_id: "py-eval",
              title: "Unsafe eval call",
              severity: "high",
              source_severity: "high",
              confidence: "high",
              priority_score: 78,
              priority_factors: [],
              status: "open",
              description: "Avoid eval",
              remediation: "Use ast.literal_eval",
              evidence: { path: "app.py", start_line: 12, snippet: "eval(x)" },
              references: [],
              comments: [],
              history: [],
              occurrences: [],
              suppressions: [],
              labels: [],
              occurrence_count: 1,
              fix_available: false,
              created_at: "2026-01-01Z",
              updated_at: "2026-01-01Z",
            }),
            { status: 200 },
          );
        }
        return new Response(JSON.stringify({ items: [] }), { status: 200 });
      }),
    );

    const { unmount } = renderWithRouter(<SettingsPage />, ["/settings?tab=policy"]);
    await userEvent.selectOptions(await screen.findByLabelText("Severity failure threshold"), "high");
    await userEvent.type(screen.getByLabelText("Blocked SPDX license identifiers"), "GPL-3.0, AGPL-3.0");
    await userEvent.click(screen.getByRole("button", { name: "Save security policy" }));

    await waitFor(() => {
      const policyCall = calls.find((c) => c.url.endsWith("/workspaces/w1/settings"));
      expect(policyCall).toBeTruthy();
      expect(JSON.parse(policyCall!.body || "{}")).toEqual({
        security_policy: {
          severity_threshold: "high",
          blocked_licenses: ["GPL-3.0", "AGPL-3.0"],
          unknown_license_is_violation: false,
          required_scanners: [],
        },
      });
    });
    unmount();

    renderWithRouter(
      <Routes>
        <Route path="/findings/:id" element={<FindingDetailPage />} />
      </Routes>,
      ["/findings/f1"],
    );
    await userEvent.type(
      await screen.findByLabelText("Suppression justification"),
      "Mitigated by upstream validation",
    );
    await userEvent.click(screen.getByRole("button", { name: "Suppress" }));
    await waitFor(() => {
      const suppCall = calls.find((c) => c.url.endsWith("/findings/f1/suppressions"));
      expect(suppCall).toBeTruthy();
      expect(JSON.parse(suppCall!.body || "{}")).toMatchObject({
        owner_id: "u1",
        reason: "Mitigated by upstream validation",
      });
    });
  });
});
