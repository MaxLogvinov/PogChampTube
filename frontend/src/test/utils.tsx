import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { vi } from "vitest";

import { App } from "../App";

type Handler = (url: string, init: RequestInit) => { status: number; body?: unknown };

/** Stubs global fetch; records calls for assertions. */
export function mockApi(handler: Handler) {
  const calls: { url: string; init: RequestInit }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init: RequestInit = {}) => {
      calls.push({ url, init });
      const { status, body } = handler(url, init);
      return new Response(status === 204 ? null : JSON.stringify(body ?? {}), {
        status,
        headers: { "Content-Type": "application/json" },
      });
    }),
  );
  return calls;
}

export const anonymous: Handler = (url) =>
  url.endsWith("/auth/me")
    ? { status: 401, body: { error: { code: "not_authenticated", message: "" } } }
    : { status: 404, body: {} };

export const ME = {
  id: "u1",
  email: "alice@example.com",
  role: "user",
  channel: { id: "c1", handle: "alice", title: "Alice", avatar_url: null },
};

export function renderApp(path = "/") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}
