// Small fetch helper for the Django REST API. Requests go to /api/v1 on the
// Next.js origin and are forwarded to Django by next.config.ts.

export class ApiError extends Error {
  readonly status: number;
  readonly data: unknown;

  constructor(status: number, data: unknown) {
    super(`Request failed with status ${status}.`);
    this.name = "ApiError";
    this.status = status;
    this.data = data;
  }
}

function getCookie(name: string): string | null {
  const prefix = `${name}=`;
  const row = document.cookie
    .split("; ")
    .find((item) => item.startsWith(prefix));
  return row ? decodeURIComponent(row.slice(prefix.length)) : null;
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers(options.headers);
  headers.set("Accept", "application/json");
  if (options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (!["GET", "HEAD", "OPTIONS"].includes(method)) {
    const token = getCookie("csrftoken");
    if (token) {
      headers.set("X-CSRFToken", token);
    }
  }

  const response = await fetch(`/api/v1${path}`, {
    ...options,
    method,
    headers,
    credentials: "same-origin",
  });

  if (response.status === 204) {
    return undefined as T;
  }
  const data: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    throw new ApiError(response.status, data);
  }
  return data as T;
}

function describe(value: unknown): string {
  if (typeof value === "string") {
    return value;
  }
  if (Array.isArray(value)) {
    return value.map(describe).join(" ");
  }
  if (value && typeof value === "object") {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => `${key}: ${describe(item)}`)
      .join("; ");
  }
  return String(value);
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (
      error.data &&
      typeof error.data === "object" &&
      !Array.isArray(error.data)
    ) {
      const entries = Object.entries(error.data as Record<string, unknown>);
      if (entries.length > 0) {
        return entries
          .map(([key, value]) => {
            const text = describe(value);
            return key === "detail" || key === "non_field_errors"
              ? text
              : `${key}: ${text}`;
          })
          .join(" ");
      }
    }
    return error.message;
  }
  if (error instanceof Error) {
    return error.message;
  }
  return "Something went wrong.";
}
