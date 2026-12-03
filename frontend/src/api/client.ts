import createClient from "openapi-fetch";
import type { paths } from "./schema";

/** Typed client generated from FastAPI's OpenAPI schema (`pnpm api-types`). */
export const client = createClient<paths>({ baseUrl: "" });

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

function messageFrom(error: unknown, status: number): string {
  if (error && typeof error === "object" && "detail" in error) {
    const detail = (error as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail) && detail[0]?.msg) return String(detail[0].msg);
  }
  return status >= 500 ? "Something went wrong on the local server." : `Request failed (${status})`;
}

/** Unwrap an openapi-fetch result, throwing a readable error. */
export async function unwrap<T>(
  promise: Promise<{ data?: T; error?: unknown; response: Response }>,
): Promise<T> {
  let result;
  try {
    result = await promise;
  } catch {
    throw new ApiError("Can't reach the local server. Is the backend running?", 0);
  }
  if (result.error !== undefined || !result.response.ok) {
    throw new ApiError(messageFrom(result.error, result.response.status), result.response.status);
  }
  return result.data as T;
}
