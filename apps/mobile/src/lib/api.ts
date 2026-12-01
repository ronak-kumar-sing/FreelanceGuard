import { API_URL } from "./config";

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
  userId?: string;
}

export async function api<T>(
  path: string,
  options: ApiOptions = {}
): Promise<T> {
  const { method = "GET", json, form, userId } = options;
  const headers: Record<string, string> = {};

  if (userId) {
    headers["X-User-Id"] = userId;
  }

  let body: string | FormData | undefined;
  if (json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(json);
  } else if (form !== undefined) {
    body = form;
  }

  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = `${API_URL}${normalizedPath}`;

  let response: Response;
  try {
    response = await fetch(url, {
      method,
      headers,
      body,
    });
  } catch {
    throw new ApiError(
      0,
      `Cannot reach the FreelanceGuard API at ${API_URL}. Is it running?`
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
    throw new ApiError(response.status, message);
  }

  return (await response.json()) as T;
}
