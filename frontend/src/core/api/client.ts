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

  const res = await fetch(path, {
    method: options.method ?? "GET",
    credentials: "same-origin",
    cache: "no-store",
    headers,
    body,
    signal: options.signal,
  });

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
