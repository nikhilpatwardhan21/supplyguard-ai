import { QueryClient } from "@tanstack/react-query";
export type Profile = {
  email: string;
  name: string;
  organisation: string;
  role: "analyst" | "admin" | "steward";
  org_id: string;
  csrf: string;
};
export const client = new QueryClient({
  defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false } },
});
export async function api<T>(
  path: string,
  body?: unknown,
  csrf?: string,
): Promise<T> {
  const r = await fetch("/api/v1/" + path, {
    method: body !== undefined ? "POST" : "GET",
    headers: {
      ...(body instanceof FormData
        ? {}
        : { "Content-Type": "application/json" }),
      "X-SupplyGuard": "web",
      "X-CSRF-Token": csrf ?? "",
    },
    body:
      body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(
      body instanceof FormData ||
        path.startsWith("approvals/") ||
        path.includes("/analyse") ||
        path.endsWith("/match")
        ? 180000
        : 30000,
    ),
  }).catch(() => {
    throw Error("Service unavailable. Check your connection and try again.");
  });
  const result = await r.json().catch(() => null);
  if (!r.ok) {
    if (r.status === 401 && path !== "auth/login") {
      client.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
      client.setQueryData(["me"], null);
      if (path === "auth/me") return null as T;
    }
    throw Error(
      result?.detail || "Service unavailable. Check that the API is running.",
    );
  }
  return result;
}
