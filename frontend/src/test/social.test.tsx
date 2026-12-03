import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { ME, anonymous, mockApi, renderApp } from "./utils";

const card = (i: number) => ({
  id: `00000000-0000-4000-8000-00000000000${i}`,
  title: `Видео ${i}`,
  duration_s: 61,
  views_count: 1500,
  published_at: new Date().toISOString(),
  thumbnail_url: `/media/v/x${i}/thumb.jpg`,
  visibility: "public",
  status: "ready",
  channel: ME.channel,
  is_short: false,
  description_snippet: "",
});

const VID = "0b0e7f8e-5c1a-4b2e-9a51-6c0f1f2d3e4f";
const video = {
  ...card(1),
  id: VID,
  description: "",
  failure_reason: null,
  moderation_state: null,
  width: 1280,
  height: 720,
  likes_count: 3,
  comments_count: 1,
  created_at: new Date().toISOString(),
  channel_subscribers: 7,
  hls_url: null,
  can_edit: false,
  viewer_reaction: null,
  viewer_subscribed: false,
};

describe("home feed", () => {
  it("renders video cards with duration, channel and views (FEED-02)", async () => {
    mockApi((url) =>
      url.includes("/feed") && !url.includes("kind=shorts")
        ? { status: 200, body: { items: [card(1), card(2)], next_cursor: null } }
        : anonymous(url, {}),
    );
    renderApp("/");
    expect(await screen.findByRole("link", { name: "Видео 1" })).toHaveAttribute(
      "href",
      "/watch?v=00000000-0000-4000-8000-000000000001",
    );
    expect(screen.getAllByText("1:01")).toHaveLength(2);
    expect(screen.getAllByText(/1,5 тыс\. просмотров/)).toHaveLength(2);
  });

  it("shows an empty state", async () => {
    mockApi((url) =>
      url.includes("/feed")
        ? { status: 200, body: { items: [], next_cursor: null } }
        : anonymous(url, {}),
    );
    renderApp("/");
    expect(await screen.findByText(/Здесь пока нет видео/)).toBeInTheDocument();
  });
});

describe("watch page social", () => {
  const api = (url: string) => {
    if (url.includes(`/videos/${VID}/comments`))
      return {
        status: 200,
        body: {
          items: [
            {
              id: "c1",
              parent_id: null,
              body: "<b>bold?</b>",
              deleted: false,
              author: ME.channel,
              created_at: new Date().toISOString(),
              replies_count: 0,
              can_delete: false,
            },
          ],
          next_cursor: null,
        },
      };
    if (url.includes("/recommendations")) return { status: 200, body: [card(2)] };
    if (url.includes(`/videos/${VID}`)) return { status: 200, body: { ...video, status: "ready" } };
    return anonymous(url, {});
  };

  it("shows comments as plain text and recommendations", async () => {
    const { container } = renderAppWith(api, `/watch?v=${VID}`);
    expect(await screen.findByText("<b>bold?</b>")).toBeInTheDocument();
    expect(container.querySelector('[aria-label="Комментарии"] b')).toBeNull();
    expect(await screen.findByRole("link", { name: "Видео 2" })).toBeInTheDocument();
    expect(screen.getByText("7 подписчиков")).toBeInTheDocument();
  });

  it("sends anonymous visitors to sign in when they like or subscribe (SOC-04)", async () => {
    renderAppWith(api, `/watch?v=${VID}`);
    const user = userEvent.setup();
    const group = await screen.findByRole("group", { name: "Оценка" });
    await user.click(within(group).getByRole("button", { name: /Нравится/ }));
    expect(await screen.findByRole("heading", { name: "Вход" })).toBeInTheDocument();
  });
});

describe("subscribe button", () => {
  it("stays subscribed after a successful click and can unsubscribe", async () => {
    const calls = mockApi((url, init) => {
      if (url.endsWith("/auth/me"))
        return { status: 200, body: { ...ME, channel: { ...ME.channel, id: "me" } } };
      if (url.endsWith("/subscription"))
        return {
          status: 200,
          body: {
            subscribed: init.method === "PUT",
            subscribers_count: init.method === "PUT" ? 8 : 7,
          },
        };
      if (url.endsWith("/me/subscriptions")) return { status: 200, body: [] };
      if (url.includes("/comments")) return { status: 200, body: { items: [], next_cursor: null } };
      if (url.includes("/recommendations")) return { status: 200, body: [] };
      if (url.includes(`/videos/${VID}`))
        return { status: 200, body: { ...video, status: "ready" } };
      return { status: 404 };
    });
    renderApp(`/watch?v=${VID}`);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Подписаться" }));
    expect(await screen.findByRole("button", { name: "Вы подписаны" })).toBeInTheDocument();
    expect(await screen.findByText("8 подписчиков")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 50)); // let refetches settle
    expect(screen.getByRole("button", { name: "Вы подписаны" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Вы подписаны" }));
    expect(await screen.findByRole("button", { name: "Подписаться" })).toBeInTheDocument();
    expect(
      calls
        .filter((c) => c.url.endsWith("/subscription") && c.init.method !== "GET")
        .map((c) => c.init.method),
    ).toEqual(["PUT", "DELETE"]);
  });
});

describe("channel page", () => {
  it("renders the header and the videos tab", async () => {
    mockApi((url) => {
      if (url.endsWith("/channels/creator"))
        return {
          status: 200,
          body: {
            id: "c9",
            handle: "creator",
            title: "Creator Studio",
            description: "",
            avatar_url: null,
            banner_url: null,
            subscribers_count: 1,
            videos_count: 2,
            viewer_subscribed: false,
            can_edit: false,
          },
        };
      if (url.includes("/channels/creator/videos"))
        return { status: 200, body: { items: [card(1), card(2)], next_cursor: null } };
      return anonymous(url, {});
    });
    renderApp("/@Creator");
    expect(await screen.findByRole("heading", { name: "Creator Studio" })).toBeInTheDocument();
    expect(screen.getByText(/1 подписчик ·/)).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Видео 2" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Подписаться" })).toBeInTheDocument();
  });

  it("rejects malformed handles without calling the API", async () => {
    const calls = mockApi(anonymous);
    renderApp("/not-a-handle");
    expect(await screen.findByText("Страница не найдена")).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes("/channels/"))).toBe(false);
  });
});

function renderAppWith(handler: Parameters<typeof mockApi>[0], path: string) {
  mockApi(handler);
  return renderApp(path);
}
