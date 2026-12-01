import { Platform } from "react-native";
import { apiUrl } from "./config";

export class ApiError extends Error {
  status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export interface ApiOptions {
  method?: string;
  json?: unknown;
  form?: FormData;
}

let tokenGetter: (() => string | null) | null = null;
let unauthorizedHandler: (() => void) | null = null;

/**
 * Register session auth callbacks so the API client can attach the native
 * bearer token and clear the session on 401 without importing React.
 */
export function registerAuthHandlers(handlers: {
  getToken: () => string | null;
  onUnauthorized: () => void;
}): () => void {
  tokenGetter = handlers.getToken;
  unauthorizedHandler = handlers.onUnauthorized;
  return () => {
    if (tokenGetter === handlers.getToken) {
      tokenGetter = null;
    }
    if (unauthorizedHandler === handlers.onUnauthorized) {
      unauthorizedHandler = null;
    }
  };
}

export async function api<T>(
  path: string,
  options: ApiOptions = {}
): Promise<T> {
  const { method = "GET", json, form } = options;
  const upperMethod = method.toUpperCase();
  const headers: Record<string, string> = {};

  if (upperMethod !== "GET" && upperMethod !== "HEAD") {
    headers["X-FreelanceGuard-CSRF"] = "1";
  }

  const token = tokenGetter ? tokenGetter() : null;
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  let body: string | FormData | undefined;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form !== undefined) {
    body = form;
  }

  const baseUrl = apiUrl();
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${baseUrl}${normalizedPath}`;

  let response: Response;
  try {
    response = await fetch(url, {
      method: upperMethod,
      headers,
      body,
      credentials: Platform.OS === "web" ? "include" : "omit",
    });
  } catch {
    throw new ApiError(
      0,
      `Cannot reach the FreelanceGuard API at ${baseUrl}. Is it running?`
    );
  }

  if (response.status === 204) {
    return undefined as unknown as T;
  }

  if (!response.ok) {
    let message = `Request failed with status ${response.status}`;
    try {
      const data: unknown = await response.json();
      if (data !== null && typeof data === "object" && "detail" in data) {
        const detail = (data as { detail: unknown }).detail;
        if (typeof detail === "string") {
          message = detail;
        } else if (Array.isArray(detail)) {
          const msgs: string[] = [];
          for (const item of detail) {
            if (
              item !== null &&
              typeof item === "object" &&
              "msg" in item &&
              typeof (item as { msg: unknown }).msg === "string"
            ) {
              msgs.push((item as { msg: string }).msg);
            }
          }
          if (msgs.length > 0) {
            message = msgs.join("; ");
          }
        }
      }
    } catch {
      // Ignore JSON parse errors on error responses
    }
    if (response.status === 401) {
      unauthorizedHandler?.();
    }
    throw new ApiError(response.status, message);
  }

  return (await response.json()) as T;
}
