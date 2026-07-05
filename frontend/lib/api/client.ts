/**
 * Type-safe API client.
 *
 * - Injects Authorization header from NextAuth session on every request
 * - Classifies HTTP errors into typed ApiError instances
 * - Never leaks raw fetch — every call goes through `apiRequest`
 */

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    public readonly code: string,
    message: string,
    public readonly details: string[] = []
  ) {
    super(message);
    this.name = "ApiError";
  }
}

const BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";

export interface ApiResponse<T> {
  success: boolean;
  data: T | null;
  message: string;
  error: { code: string; details: string[] } | null;
}

async function getAuthHeader(): Promise<Record<string, string>> {
  // On the client, pull from NextAuth session cookie via the session endpoint
  if (typeof window !== "undefined") {
    try {
      const { getSession } = await import("next-auth/react");
      const session = await getSession();
      const token = (session as Record<string, unknown> | null)?.accessToken;
      if (typeof token === "string") {
        return { Authorization: `Bearer ${token}` };
      }
    } catch {
      // In dev mode without Cognito, no token is sent — backend returns stub user
    }
  }
  return {};
}

export async function apiRequest<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const authHeaders = await getAuthHeader();

  const response = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...authHeaders,
      ...options.headers,
    },
  });

  if (response.status === 204) {
    return undefined as T;
  }

  const json = (await response.json()) as ApiResponse<T>;

  if (!response.ok || !json.success) {
    throw new ApiError(
      response.status,
      json.error?.code ?? "UNKNOWN_ERROR",
      json.message || `Request failed with status ${response.status}`,
      json.error?.details ?? []
    );
  }

  return json.data as T;
}

export async function apiUpload<T>(
  path: string,
  formData: FormData
): Promise<T> {
  const authHeaders = await getAuthHeader();

  const response = await fetch(`${BASE_URL}${path}`, {
    method: "POST",
    headers: { ...authHeaders },
    body: formData,
  });

  const json = (await response.json()) as ApiResponse<T>;

  if (!response.ok || !json.success) {
    throw new ApiError(
      response.status,
      json.error?.code ?? "UNKNOWN_ERROR",
      json.message || `Upload failed with status ${response.status}`,
      json.error?.details ?? []
    );
  }

  return json.data as T;
}
