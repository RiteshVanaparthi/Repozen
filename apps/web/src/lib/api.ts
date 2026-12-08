export const API_PREFIX = "/api/v1";

let memoryCsrfToken = "";

export function setCsrfToken(token: string): void {
  memoryCsrfToken = token;
}

export function getCsrfToken(): string {
  if (typeof document !== "undefined") {
    const match = document.cookie
      .split("; ")
      .find((row) => row.startsWith("repozen_csrf="));
    if (match) {
      return decodeURIComponent(match.split("=").slice(1).join("="));
    }
  }
  return memoryCsrfToken;
}

export class ApiRequestError extends Error {
  status: number;
  code: string;
  details: Record<string, unknown>;

  constructor(
    status: number,
    code: string,
    message: string,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function parseErrorResponse(res: Response): Promise<ApiRequestError> {
  try {
    const data = (await res.json()) as {
      error?: { code?: string; message?: string; details?: Record<string, unknown> };
    };
    if (data?.error) {
      return new ApiRequestError(
        res.status,
        data.error.code || "http_error",
        data.error.message || `Request failed (${res.status})`,
        data.error.details || {},
      );
    }
  } catch {
    // Non-JSON error body
  }
  return new ApiRequestError(res.status, "http_error", `Request failed (${res.status})`);
}

export async function apiFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers || {});
  const isFormData = typeof FormData !== "undefined" && init.body instanceof FormData;
  if (!isFormData && init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }
  const url = path.startsWith("/") ? `${API_PREFIX}${path}` : `${API_PREFIX}/${path}`;
  const res = await fetch(url, {
    ...init,
    headers,
    credentials: "include",
  });
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export async function apiDownload(
  path: string,
  init: RequestInit = {},
  fallbackFilename = "repozen-export",
): Promise<string> {
  const method = (init.method || "POST").toUpperCase();
  const headers = new Headers(init.headers || {});
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const csrf = getCsrfToken();
    if (csrf) {
      headers.set("X-CSRF-Token", csrf);
    }
  }
  const url = path.startsWith("/") ? `${API_PREFIX}${path}` : `${API_PREFIX}/${path}`;
  const res = await fetch(url, {
    ...init,
    headers,
    credentials: "include",
  });
  if (!res.ok) {
    throw await parseErrorResponse(res);
  }
  const blob = await res.blob();
  const disposition = res.headers.get("Content-Disposition") || "";
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || fallbackFilename;
  const objectUrl = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = objectUrl;
  anchor.download = filename;
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(objectUrl);
  return filename;
}
