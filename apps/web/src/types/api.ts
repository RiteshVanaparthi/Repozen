export type Role = "owner" | "admin" | "developer" | "viewer";
export type Severity = "critical" | "high" | "medium" | "low" | "info";

export interface NotificationPreferences {
  notify_severity: Severity;
  email_enabled: boolean;
  email_configured: boolean;
}
export type FindingStatus =
  | "open"
  | "in_review"
  | "accepted_risk"
  | "false_positive"
  | "fixed"
  | "reopened";
export type Category = "dependency" | "secret" | "sast" | "other";

export interface User {
  id: string;
  email: string;
  name: string;
  created_at: string;
  last_login_at?: string | null;
}

export interface WorkspaceBrief {
  id: string;
  name: string;
  slug: string;
  role: Role;
  description?: string;
  repository_count?: number;
  open_findings?: number;
  settings?: WorkspaceSettings;
}

export interface SecurityPolicy {
  severity_threshold?: Severity | null;
  blocked_licenses?: string[];
  unknown_license_is_violation?: boolean;
  required_scanners?: Array<"dependency" | "secret" | "sast">;
}

export interface ScanPolicyResult {
  status: "pass" | "fail";
  violations: Array<{
    type: string;
    finding_id?: string;
    severity?: string;
    threshold?: string;
    package?: string;
    license?: string;
    blocked_ids?: string[];
    scanner?: string;
    status?: string;
    manifest_path?: string;
  }>;
  coverage: Record<string, string>;
}

export interface WorkspaceSettings {
  scanners?: {
    dependency?: boolean;
    secret?: boolean;
    sast?: boolean;
  };
  notify_severity?: Severity;
  retention_days?: number;
  allow_external_ai?: boolean;
  security_policy?: SecurityPolicy;
}

export interface MeResponse {
  user: User;
  workspaces: WorkspaceBrief[];
  csrf_token: string;
}

export interface AuthSessionItem {
  id: string;
  created_at: string;
  last_used_at: string;
  expires_at: string;
  ip_address: string | null;
  user_agent: string | null;
  current: boolean;
}

export interface Job {
  id: string;
  type: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  progress: number;
  message: string;
  error: string | null;
  cancel_requested: boolean;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  result: Record<string, unknown>;
}

export interface ScannerRun {
  id: string;
  scanner: string;
  version: string | null;
  status: "succeeded" | "failed" | "skipped" | "degraded";
  exit_code: number | null;
  warnings: string[];
  stats: Record<string, unknown>;
  error: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface Scan {
  id: string;
  workspace_id: string;
  repository_id: string;
  commit_sha: string;
  trigger: string;
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled";
  scanners: string[];
  stats: Record<string, unknown>;
  error: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  scanner_runs?: ScannerRun[];
}

export interface Snapshot {
  id: string;
  commit_sha: string;
  ref: string;
  context?: string;
  pr_number?: number | null;
  status: string;
  stats: {
    file_count?: number;
    indexed_bytes?: number;
    symbols?: number;
    imports?: number;
    dependencies?: number;
    dependency_edges?: number;
    warnings?: string[];
    skipped?: Record<string, number>;
    tool_versions?: Record<string, string>;
    indexed_at?: string;
    architecture?: {
      frameworks: string[];
      entry_points: string[];
      languages: { language: string; files: number; bytes: number; percent: number }[];
      top_directories: { path: string; files: number; bytes: number }[];
    };
  };
  created_at: string;
  completed_at: string | null;
}

export interface Repository {
  id: string;
  workspace_id: string;
  provider: string;
  external_id: string | null;
  owner: string;
  name: string;
  full_name: string;
  url: string | null;
  visibility: string;
  default_branch: string;
  status: string;
  last_indexed_commit: string | null;
  languages: Record<string, { files: number; bytes: number; percent: number }>;
  size_bytes: number;
  error: string | null;
  settings: Record<string, unknown>;
  last_scanned_at: string | null;
  created_at: string;
  updated_at: string;
  open_findings?: number;
  findings_by_severity?: Record<string, number>;
  latest_scan?: Scan;
  latest_snapshot?: Snapshot | null;
  active_job?: {
    id: string;
    type: string;
    status: string;
    progress: number;
    message: string;
  } | null;
}

export interface TreeNode {
  name: string;
  path: string;
  type: "file" | "directory";
  children?: TreeNode[];
}

export interface FileRecordItem {
  path: string;
  language: string;
  size_bytes: number;
  line_count: number;
}

export interface CodeSymbolItem {
  id?: string;
  name: string;
  qualified_name: string;
  kind: string;
  parent: string | null;
  path?: string;
  start_line: number;
  end_line: number;
  signature: string;
  language?: string;
}

export interface CodeImportItem {
  module: string;
  imported_name: string | null;
  line: number;
}

export interface ReachabilityInfo {
  status: "probable_reachable" | "appears_used" | "unknown";
  confidence: "high" | "medium" | "low";
  evidence: Array<{ path: string; line: number; module: string }>;
  vulnerable_code_path?: string;
  rationale: string;
}

export interface DependencyItem {
  id: string;
  ecosystem: string;
  name: string;
  version: string | null;
  requirement: string | null;
  direct: boolean;
  scope: string;
  manifest_path: string;
  depth: number;
  metadata: {
    chain?: string[];
    outdated?: boolean | null;
    latest_version?: string | null;
    resolved?: boolean;
    license?: string | string[] | { type?: string; name?: string };
    licenses?: string | string[] | Array<{ type?: string; name?: string }>;
    reachability?: ReachabilityInfo;
  };
  vulnerable: boolean;
  finding_ids: string[];
}

export interface PriorityFactor {
  label: string;
  delta: number;
}

export interface FindingSummary {
  id: string;
  repository_id: string;
  repository_name: string;
  category: Category;
  scanner: string;
  rule_id: string;
  title: string;
  severity: Severity;
  source_severity: Severity;
  confidence: "high" | "medium" | "low";
  priority_score: number;
  priority_factors: PriorityFactor[];
  status: FindingStatus;
  package_name: string | null;
  package_version: string | null;
  path: string | null;
  start_line: number | null;
  fix_available: boolean;
  fixed_version: string | null;
  occurrence_count: number;
  assignee_id: string | null;
  labels: string[];
  suppressed_until: string | null;
  suppression_active?: boolean;
  created_at: string;
  updated_at: string;
}

export interface FindingDetail extends FindingSummary {
  description: string;
  remediation: string;
  evidence: {
    path?: string;
    start_line?: number;
    end_line?: number;
    snippet?: string;
    direct?: boolean;
    chain?: string[];
    advisory_ids?: string[];
    detector?: string;
    secret_type?: string;
    [key: string]: unknown;
  };
  references: { type: string; url: string }[];
  package_ecosystem: string | null;
  manifest_path: string | null;
  first_seen_scan_id: string | null;
  last_seen_scan_id: string | null;
  due_date: string | null;
  assignee: User | null;
  history: {
    id: string;
    from_status: string | null;
    to_status: string;
    actor_id: string | null;
    actor_label: string;
    reason: string;
    created_at: string;
  }[];
  comments: {
    id: string;
    author_id: string | null;
    author_label: string;
    body: string;
    created_at: string;
    updated_at: string;
  }[];
  occurrences: {
    id: string;
    scan_id: string;
    commit_sha: string;
    path: string | null;
    start_line: number | null;
    end_line: number | null;
    created_at: string;
  }[];
  suppressions: {
    id: string;
    reason: string;
    owner_id?: string | null;
    scope: string;
    created_by_id: string | null;
    created_at: string;
    expires_at: string | null;
    revoked_at: string | null;
  }[];
}

export interface RemediationVerificationItem {
  id: string;
  scan_id: string;
  status: "pending" | "not_detected" | "still_present" | "inconclusive" | string;
  evidence: Record<string, unknown>;
  note: string | null;
  created_at: string;
  completed_at: string | null;
}

export interface FindingStats {
  total: number;
  active: number;
  fixable: number;
  by_severity: Record<string, number>;
  by_status: Record<string, number>;
  by_category: Record<string, number>;
  by_scanner: Record<string, number>;
  by_repository: { repository_id: string; repository_name: string; findings: number }[];
  mean_time_to_fix_hours: number | null;
}

export interface TrendPoint {
  scan_id: string;
  repository_id: string;
  repository_name: string;
  commit_sha: string;
  created_at: string;
  new_findings: number;
  fixed_findings: number;
  critical: number;
  high: number;
  medium: number;
  low: number;
}

export interface AICitation {
  id: string;
  path: string;
  language: string;
  start_line: number;
  end_line: number;
  commit_sha?: string | null;
  excerpt: string;
}

export interface AIResponse {
  answer: string;
  citations: AICitation[];
  provider: string;
  model: string;
  external: boolean;
  context_chars: number;
  insufficient_evidence: boolean;
  preview_only: boolean;
  advisory: boolean;
  disclaimer: string;
  outbound_payload?: { role: string; content: string }[];
  diff?: string | null;
  diff_validation?: {
    valid: boolean;
    reason: string;
    files: string[];
  } | null;
  rollback_guidance?: string | null;
}

export interface AIConfig {
  provider: "disabled" | "ollama" | "openai_compatible";
  base_url: string | null;
  model: string | null;
  external_enabled: boolean;
  disclosure_acknowledged: boolean;
  api_key_configured: boolean;
  available: boolean;
  reason: string;
  external?: boolean;
  updated_at?: string | null;
}

export interface NotificationItem {
  id: string;
  type: string;
  title: string;
  body: string;
  level: string;
  link: string | null;
  read_at: string | null;
  created_at: string;
  workspace_name?: string;
}

export interface WorkspaceMemberItem {
  id: string;
  user_id: string;
  email: string;
  name: string;
  role: Role;
  created_at: string;
}

export interface InvitationItem {
  id: string;
  email: string;
  role: Role;
  expires_at: string;
  accepted_at: string | null;
  created_at: string;
  invite_url?: string | null;
  email_delivery?: "queued" | "sent" | "failed" | "cancelled" | "not_configured" | null;
}

export interface AuditLogItem {
  id: string;
  action: string;
  actor_id: string | null;
  actor_label: string;
  target_type: string;
  target_id: string | null;
  metadata: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface GitHubIntegrationStatus {
  connected: boolean;
  provider: string;
  kind?: string;
  external_account?: string | null;
  auto_scan?: boolean;
  post_pr_summary?: boolean;
  has_webhook_secret?: boolean;
  status?: string;
  scopes?: string[];
  webhook_url?: string;
  webhook_secret?: string;
  webhook_secret_notice?: string;
}
