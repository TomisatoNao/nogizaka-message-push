export class ApiError extends Error {
  status: number;
  code?: string;
  errors: string[];
  payload?: Record<string, unknown>;

  constructor(
    message: string,
    status: number,
    payload?: Record<string, unknown>,
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.payload = payload;
    this.code = typeof payload?.error === "string" ? payload.error : undefined;
    this.errors = Array.isArray(payload?.errors)
      ? payload.errors.map(String)
      : message
        ? [message]
        : [];
  }
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  headers?: Record<string, string>;
  skipAuthRefresh?: boolean;
}

let refreshPromise: Promise<boolean> | null = null;

async function tryRefreshSession(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = fetch("/api/auth/refresh", {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
      headers: { Accept: "application/json" },
    })
      .then((r) => r.ok)
      .catch(() => false)
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

export async function apiRequest<T>(
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const headers: Record<string, string> = {
    Accept: "application/json",
    ...(options.headers ?? {}),
  };
  let body: string | undefined;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  const doFetch = () =>
    fetch(path, {
      method: options.method ?? "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers,
      body,
      signal: options.signal,
    });

  let res = await doFetch();

  // Automatic 401 session refresh (matches V1 /api/auth/refresh flow)
  if (
    res.status === 401 &&
    !options.skipAuthRefresh &&
    !path.startsWith("/api/auth/")
  ) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      res = await doFetch();
    }
  }

  const text = await res.text();
  let data: Record<string, unknown> = {};
  if (text) {
    try {
      data = JSON.parse(text) as Record<string, unknown>;
    } catch {
      if (!res.ok) {
        throw new ApiError(`HTTP ${res.status}`, res.status);
      }
    }
  }

  if (!res.ok || data.ok === false) {
    const errs = Array.isArray(data.errors) ? data.errors.map(String) : [];
    const msg =
      errs[0] ||
      (typeof data.msg === "string" && data.msg) ||
      (typeof data.error === "string" && data.error) ||
      `HTTP ${res.status}`;
    throw new ApiError(msg, res.status, data);
  }

  return data as T;
}

export async function apiBlobRequest(
  path: string,
  options: RequestOptions = {},
): Promise<Blob> {
  const headers: Record<string, string> = {
    Accept: "image/png, application/json",
    ...(options.headers ?? {}),
  };
  let body: string | undefined;
  if (options.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(options.body);
  }

  const doFetch = () =>
    fetch(path, {
      method: options.method ?? "GET",
      credentials: "same-origin",
      cache: "no-store",
      headers,
      body,
      signal: options.signal,
    });

  let res = await doFetch();

  if (
    res.status === 401 &&
    !options.skipAuthRefresh &&
    !path.startsWith("/api/auth/")
  ) {
    const refreshed = await tryRefreshSession();
    if (refreshed) {
      res = await doFetch();
    }
  }

  if (!res.ok) {
    const text = await res.text();
    let data: Record<string, unknown> = {};
    if (text) {
      try {
        data = JSON.parse(text) as Record<string, unknown>;
      } catch {
        throw new ApiError(`HTTP ${res.status}`, res.status);
      }
    }
    const errs = Array.isArray(data.errors) ? data.errors.map(String) : [];
    const msg =
      errs[0] ||
      (typeof data.msg === "string" && data.msg) ||
      (typeof data.error === "string" && data.error) ||
      `HTTP ${res.status}`;
    throw new ApiError(msg, res.status, data);
  }

  return await res.blob();
}
