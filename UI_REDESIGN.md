# Repozen UI Redesign

Frontend redesign of `apps/web/` featuring layered translucent surfaces, solid high-contrast working panels, refined dark/light palettes, and monospace technical metadata.

> **Status:** Implemented across all routes, verified with TypeScript, ESLint, Vitest, and Vite build, rebuilt into the local Docker Compose stack, and tracked on branch `codex/supply-chain-gates`.

---

## 1. Design Philosophy & Visual Direction

The earlier flat dark-slate layout was replaced with a higher-contrast security-engineering interface:

- **Palette:** Deep midnight graphite (`#080B12` → `#0C111B`) paired with layered slate surfaces (`#111827`, `#151E2D`), restrained electric violet-indigo (`#8B7CFF` accents, WCAG AA `#6B5BE8` primary solid fills), and crisp cool cyan (`#5BCDF2`).
- **Selective Translucency:** Controlled `backdrop-filter` blur & saturation, specular top-edge inner highlights (`inset 0 1px 0`), delicate rim gradients (`.rz-rim-line`), and layered ambient shadows — applied to navigation chrome, command heroes, modals, popovers, and interactive cards while keeping dense tables, forms, code viewers, and scanner evidence on solid high-contrast working surfaces.
- **Atmospheric Depth (Zero Distraction):** Fixed GPU-friendly radial indigo/cyan lighting pools, a radially masked 48px architectural grid, and CSP-safe SVG micro-grain (`data:image/svg+xml`). No floating particles or distracting ambient motion.
- **Dual-Theme Parity:** Dark (`#080B12`) and Light (`#EEF2F8`) palettes are tuned independently rather than inverted, with verified contrast and matched surface hierarchy.

---

## 2. Color & Typography System (`src/index.css`)

| Token Group | Dark (`.dark`) | Light (`:root`) |
|---|---|---|
| Canvas / Secondary | `#080B12` / `#0C111B` | `#EEF2F8` / `#E5EBF5` |
| Solid Working Surface / Elevated | `#111827` / `#151E2D` | `#FFFFFF` / `#FAFCFF` |
| Inset / Code Surface | `#0A0F18` / `#090D16` | `#F2F5FB` / `#F5F7FC` |
| Primary / Secondary Text | `#F3F5FA` / `#A1AABB` | `#0B1220` / `#334155` |
| Muted / Faint Text (AA tuned) | `#8895AA` / `#7C899E` | `#4D5D75` / `#5E6E86` |
| Primary Accent (Fill / Luminous / Text) | `#6B5BE8` / `#8B7CFF` / `#BFB5FF` | `#5746E2` / `#7060F4` / `#4635C7` |
| Secondary Accent (Cyan / Text) | `#5BCDF2` / `#8CE1FB` | `#088CB8` / `#066A8C` |
| Semantic (Success / Warning / Danger) | `#34D399` / `#F5B14C` / `#EB5B6F` | `#059669` / `#C87407` / `#D43652` |

- **Typography:** Zero external CDN dependencies (`font-src 'self'` CSP compliant). Crisp sans stack (`Segoe UI Variable Display/Text`, `Inter`, system sans) paired with monospace (`Cascadia Code`, `JetBrains Mono`, `SF Mono`, `ui-monospace`) for commit SHAs, branches, file paths, rule IDs, package versions, and code symbols. All metrics, counts, line numbers, and timestamps use `tabular-nums`.
- **Note on primary button contrast:** Solid primary buttons use `#6B5BE8` (gradient `#7464F0 → #5B4BD8`) with white text to maintain WCAG AA contrast while reserving luminous `#8B7CFF` for borders, focus rings, icons, indicators, and atmospheric light.

---

## 3. Liquid Glass Material System (`@layer components`)

All material classes reside in Tailwind v4 `@layer components` so spacing/layout utilities compose predictably, with `@supports not (backdrop-filter: blur(1px))` solid fallbacks:

- `.rz-glass-primary` — Hero command panels, dashboard overview, reporting studio (`blur(22px) saturate(145%)`, sheen overlay, inner highlight).
- `.rz-glass-floating` — Floating rounded sidebar rail, sticky topbar, sticky bulk triage bar (`blur(20px) saturate(155%)`).
- `.rz-glass-subtle` — Filter toolbars, contextual rails, embedded telemetry cells (`blur(14px) saturate(130%)`).
- `.rz-glass-elevated` — Dropdowns, chart tooltips, AI advisory callouts, toasts (`blur(24px) saturate(155%)`).
- `.rz-glass-modal` — Command palette (`Ctrl/⌘+K`), dialogs, notification popover, mobile drawer, auth frame (`blur(28px) saturate(165%)`).
- `.rz-glass-interactive` — Repository cards, report format selector cards, interactive metric links (hover rim brightening + subtle `-1px` lift).
- `.rz-surface-solid` — Dense tables, forms, scanner evidence panels, code viewers.

---

## 4. Reusable Components & Signature Visual Elements

- **`src/components/SecurityVisuals.tsx`** *(new)*:
  - `SecurityPostureRing` — Bespoke segmented radial ring driven strictly by persisted `FindingStats.by_severity` counts. Displays actual active findings count in the center — **never invents a synthetic security score**.
  - `RepositoryEmblem` — Distinct monoline identity marks for GitHub, ZIP archive, and local repositories.
  - `ScanPipelineBar` — Real-state job progression bar (`Queued` → `Running` → `Complete/Failed/Cancelled`) using actual backend progress/status.
  - `TechMetaPill` — Uniform monospace pill for commit SHAs, branches, rule IDs, and format specs.
  - `GlassChartTooltip` — Custom liquid-glass Recharts tooltip adapted for both themes.
- **`src/components/ui.tsx`**: Added `GlassPanel` (with optional `.rz-rim-line`), surface `variant` prop on `Card`, `eyebrow` on `PageHeader`, `.rz-btn-primary`, luminous gradient underline & frosted segmented `Tabs`, refined `Switch`, glass `Modal`/`DropdownMenu`, and cohesive `rounded-[12px]` banners.
- **`src/components/AppShell.tsx`**: Floating inset rounded desktop sidebar rail (`244px ↔ 68px` collapsible, persisted), `.rz-nav-active` luminous active-route pill, floating sticky glass topbar with `⌘K` trigger, theme toggle, glass notification popover, account menu, and glass mobile drawer.
- **`src/components/CommandPalette.tsx`**: Liquid-glass `Ctrl/⌘+K` command modal for real routes, loaded repositories, workspace switching, theme toggle, and sidebar toggle.
- **`src/components/CodeBlock.tsx`**, **`DependencyGraph.tsx`**, **`Toast.tsx`**: Upgraded surfaces, rim styling, syntax highlight tokens, glass toasts, and tech-grid SVG dependency graph canvas.
- **`public/repozen-mark.svg`**: Refined Midnight Intelligence shield-graph mark matching the new palette.

---

## 5. Page-by-Page Transformation

1. **Dashboard (`DashboardPage.tsx`):** Replaced conventional 4-box top row with an **asymmetric Security Intelligence Command Center** (`xl:grid-cols-12`): primary glass command panel (summary region + hairline-divided 4-metric telemetry strip) paired with the bespoke **`SecurityPostureRing`** panel; asymmetric analytics row (`Scan Activity Trends` area chart with solid single-point nodes + `Findings by Severity` bar chart + accessible `Table view` toggle + custom `GlassChartTooltip`); scanner category composition bar; exposure ranking with `RepositoryEmblem`s; and recent background jobs with `ScanPipelineBar`, retry, and cancel controls.
2. **Repositories (`RepositoriesPage.tsx`):** Glass hero header with live source/status/finding telemetry strip, glass filter bar, `md:grid-cols-2 2xl:grid-cols-3` `.rz-glass-interactive` repository cards (prevents premature name truncation at `1440px`), `RepositoryEmblem`, `ScanPipelineBar`, crisp table view, and glass drag-and-drop Add Repository modal.
3. **Repository Detail (`RepositoryDetailPage.tsx`):** Liquid-glass hero banner with `RepositoryEmblem`, snapshot context badge (`PR #N` vs default branch), copyable commit SHA pill, live job pipeline bar, gradient-underlined tabs, glass Architecture Summary & Language Distribution overview (correct singular/plural file labels), distinctive Code Explorer (`Files`/`Search`/`Symbols` glass rail + solid `CodeBlock` + imports/symbols inspector), Dependencies & interactive `DependencyGraph`, repository-scoped Findings table, and expandable Scans & Compare view.
4. **Findings Inbox (`FindingsPage.tsx`):** Glass hero header with interactive clickable severity filter pills (derived from live `statsQuery` counts), wide-search glass filter toolbar, sticky floating liquid-glass bulk triage bar, high-density solid desktop table (unclipped `Location` column at `1440px`, coral-red left hairline on critical rows), and responsive mobile triage cards via `useMediaQuery`.
5. **Finding Detail (`FindingDetailPage.tsx`):** Glass investigation header with copyable rule ID pill, clear visual separation between **Verified Scanner Evidence** (cyan-accented solid technical surface, masked-secret alert, explorer deep link, dependency chain & cautious reachability) and **AI Advisory Output** (violet-indigo `.rz-glass-elevated` panel clearly marked *Advisory — Never Auto-Applied* with diff validation and rollback guidance), Remediation Verification panel, Discussion thread, and sticky right rail (Triage & Assignment, Explainable Priority Breakdown, Time-Bounded Suppression with required `owner_id`, Audit timeline).
6. **AI Assistant (`AIAssistantPage.tsx`):** Grounded Intelligence Console with integrated privacy/provider telemetry strip, glass context/prompts rail, elevated prompt composer (`Ctrl/⌘+Enter`), advisory response card, redacted outbound payload `CodeBlock`, and commit-pinned evidence citations (auto-detecting pre-numbered excerpts to avoid duplicate line numbers).
7. **Reports & Exports (`ReportsPage.tsx`):** Balanced 2×3 Reporting Studio (`SARIF 2.1.0` featured across 2 cols + `JSON`, `CSV`, `HTML`, `PDF`) paired with a live **Artifact Manifest Preview** (`repozen-report.<format>`, commit SHA, last scan date, active findings count) and provenance checklist.
8. **Settings (`SettingsPage.tsx`):** Glass hero header, sticky floating glass left navigation rail (collapsible horizontal pills on mobile), preserving all 8 sections (`General & Scanners`, `Security Policy`, `Members & Invites`, `GitHub Integration`, `AI & Privacy`, `Audit Logs`, `Notifications`, `Account & Sessions`), hydration guards, RBAC banners, and confirmation dialogs.
9. **Authentication (`AuthPages.tsx`):** Full-viewport atmospheric Midnight Intelligence backdrop across `/login`, `/register`, `/reset-password`, and `/accept-invite` with asymmetric desktop hero, minimalist static pipeline SVG diagram (`INGEST → INDEX → SCAN → VERIFY`), frosted trust cards, floating theme pill, and `.rz-glass-modal` form frame.

---

## 6. Visual QA Iterations & Bugs Caught

Captured and inspected 30 live screenshots in headless Google Chrome against `repozen-web-1` (`http://127.0.0.1:8080`) using the live local E2E workspace (`e2e-workspace-284690/e2e-sample`, 18 real findings across dependency/secret/SAST scanners) at `1440×900` (dark & light), `1280×800`, `768×1024`, and `390×844` (dark & light):

1. **Sidebar active pill clipping (`AppShell.tsx`):** Moved luminous left indicator bar from `left-0` to `left-[3px]` so it nests cleanly inside rounded corners.
2. **Single-point trend chart dots (`DashboardPage.tsx`):** Added solid glowing node dots when `trends.length <= 2` so single-scan workspaces render crisp data markers instead of hollow dots.
3. **Hero metric baseline misalignment at `1280px` (`DashboardPage.tsx`):** Prevented label wrapping and locked numerals with `justify-start` across all 4 telemetry columns.
4. **Findings table `Location` clipping & squeezed search input (`FindingsPage.tsx`):** Tightened padding, capped `Repository` column width, widened search `flex-[2_1_260px]` — `app/settings.py:2` and `requirements.txt` render unclipped at `1440px`.
5. **Duplicate line numbers in AI citations (`AIAssistantPage.tsx`):** Suppressed gutter numbering when backend excerpts already carry `N: ` line prefixes.
6. **Reports 5-card orphan grid cell (`ReportsPage.tsx`):** Featured `SARIF 2.1.0` across 2 columns (`sm:col-span-2 xl:col-span-2`) for balanced 2×3 symmetry.
7. **Repository card title truncation & pluralization (`RepositoriesPage.tsx`, `RepositoryDetailPage.tsx`):** Switched card grid to `md:grid-cols-2 2xl:grid-cols-3`, harmonized overview inset tile radii to `rounded-[10px]`, and fixed `1 file` singular grammar.
8. **Zero horizontal overflow & zero page errors** across all 9 checked desktop/tablet/mobile viewports (`scrollWidth === innerWidth`).

---

## 7. Verification & Environment Notes

- `apps/web`: `npm run typecheck`, `npm run typecheck:e2e`, `npm run lint`, `npm test` (15/15 passing), and `npm run build` (clean split-vendor bundle).
- **Remediation verification API & polling fix:** Updated `apps/web` status types, `StatusBadge`, and `FindingDetailPage` polling to match backend statuses (`pending`, `not_detected`, `still_present`, `inconclusive`), and rebuilt the local Compose stack so `/findings/{id}/remediation-verifications` and Alembic migration `e1c8f4a2b7d9` are active.
- **No backend/security regressions:** All routes, API contracts, CSRF tokens, RBAC rules, workspace isolation, AI privacy/redaction controls, secret masking, and export handlers remain preserved.
