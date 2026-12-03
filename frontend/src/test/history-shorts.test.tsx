import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ME, anonymous, mockApi, renderApp } from "./utils";

const card = (id: string, title: string, extra: Record<string, unknown> = {}) => ({
  id,
  title,
  duration_s: 20,
  views_count: 1200,
  published_at: new Date().toISOString(),
  thumbnail_url: null,
  visibility: "public",
  status: "ready",
  channel: { id: "c2", handle: "bob", title: "Bob", avatar_url: null },
  is_short: false,
  description_snippet: "Описание <b>без html</b>",
  ...extra,
});
const A = "00000000-0000-4000-8000-00000000000a";
const B = "00000000-0000-4000-8000-00000000000b";
const page = (items: unknown[]) => ({ status: 200, body: { items, next_cursor: null } });

describe("watch history (HIST)", () => {
  it("lists watched videos, removes one and clears all", async () => {
    let items = [
      { video: card(A, "Первое"), watched_at: new Date().toISOString() },
      { video: card(B, "Второе"), watched_at: new Date().toISOString() },
    ];
    const calls = mockApi((url, init) => {
      if (url.endsWith("/auth/me")) return { status: 200, body: ME };
      if (url.includes("/me/history")) {
        if (init.method === "DELETE") {
          items = url.endsWith(`/me/history/${A}`) ? items.filter((i) => i.video.id !== A) : [];
          return { status: 204 };
        }
        return page(items);
      }
      return { status: 200, body: [] };
    });
    renderApp("/feed/history");
    expect(await screen.findByRole("link", { name: "Первое" })).toBeInTheDocument();
    expect(screen.getAllByText(/^Просмотрено/)).toHaveLength(2);
    // The description snippet is plain text (SEC-02).
    expect(screen.getAllByText("Описание <b>без html</b>")).toHaveLength(2);

    await userEvent.click(screen.getByRole("button", { name: "Удалить из истории: Первое" }));
    expect(await screen.findByRole("link", { name: "Второе" })).toBeInTheDocument();
    await vi.waitFor(() =>
      expect(screen.queryByRole("link", { name: "Первое" })).not.toBeInTheDocument(),
    );

    await userEvent.click(screen.getByRole("button", { name: "Очистить историю" }));
    const dialog = screen.getByRole("dialog", { name: "Очистить историю просмотров?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "Очистить" }));
    expect(
      await screen.findByText("Здесь появятся видео, которые вы начнёте смотреть."),
    ).toBeInTheDocument();
    expect(calls.filter((c) => c.init.method === "DELETE").map((c) => c.url)).toEqual([
      `/api/v1/me/history/${A}`,
      "/api/v1/me/history",
    ]);
  });

  it("sends anonymous visitors to the login page", async () => {
    mockApi((url) => anonymous(url, {}));
    renderApp("/feed/history");
    expect(await screen.findByRole("heading", { name: "Вход" })).toBeInTheDocument();
  });
});

describe("Shorts (SHORT)", () => {
  it("shows a Shorts shelf above the video grid; Shorts open in the Shorts player", async () => {
    const calls = mockApi((url) => {
      if (url.includes("kind=shorts")) return page([card(A, "Вертикальное", { is_short: true })]);
      if (url.includes("/feed")) return page([card(B, "Обычное")]);
      return anonymous(url, {});
    });
    renderApp("/");
    const shelf = await screen.findByRole("region", { name: "Shorts" });
    expect(within(shelf).getByRole("link", { name: "Вертикальное" })).toHaveAttribute(
      "href",
      `/shorts/${A}`,
    );
    expect(screen.getByRole("link", { name: "Обычное" })).toHaveAttribute("href", `/watch?v=${B}`);
    // The grid asks for regular videos only.
    expect(calls.some((c) => c.url.includes("/feed?kind=videos"))).toBe(true);
  });
});

describe("search results", () => {
  it("are large cards with channel and description; a Short links to the Shorts player", async () => {
    mockApi((url) =>
      url.includes("/search")
        ? page([card(A, "Найденное"), card(B, "Короткое", { is_short: true })])
        : anonymous(url, {}),
    );
    renderApp("/results?q=test");
    expect(await screen.findByRole("link", { name: "Найденное" })).toHaveAttribute(
      "href",
      `/watch?v=${A}`,
    );
    expect(screen.getByRole("link", { name: "Короткое" })).toHaveAttribute("href", `/shorts/${B}`);
    expect(screen.getAllByText("Описание <b>без html</b>")).toHaveLength(2);
  });
});

describe("Навигатор", () => {
  it("lists sections in the sidebar and shows an empty-section page", async () => {
    mockApi((url) => anonymous(url, {}));
    renderApp("/feed/music");
    expect(await screen.findByRole("heading", { name: "Музыка" })).toBeInTheDocument();
    expect(screen.getByText(/В этом разделе пока нет контента/)).toBeInTheDocument();
    renderApp("/feed/unknown-section");
    expect(await screen.findByRole("heading", { name: "Страница не найдена" })).toBeInTheDocument();
  });
});

describe("Shorts player page", () => {
  const detail = (isShort: boolean) => ({
    ...card(A, isShort ? "Вертикальное" : "Горизонтальное", { is_short: isShort }),
    description: "",
    failure_reason: null,
    moderation_state: null,
    width: isShort ? 720 : 1280,
    height: isShort ? 1280 : 720,
    likes_count: 0,
    comments_count: 3,
    created_at: new Date().toISOString(),
    channel_subscribers: 1,
    hls_url: null,
    can_edit: false,
    viewer_reaction: null,
    viewer_subscribed: false,
  });

  it("opens a Short by link with its title, channel and a link to comments", async () => {
    mockApi((url) => {
      if (url.endsWith(`/videos/${A}`)) return { status: 200, body: detail(true) };
      if (url.includes("kind=shorts")) return page([]);
      return anonymous(url, {});
    });
    renderApp(`/shorts/${A}`);
    expect(await screen.findByRole("heading", { name: "Вертикальное" })).toBeInTheDocument();
    expect(screen.getByRole("feed", { name: "Shorts" })).toHaveAttribute("tabindex", "0");
    expect(screen.getByRole("link", { name: "Комментарии (3)" })).toHaveAttribute(
      "href",
      `/watch?v=${A}`,
    );
  });

  it("sends a regular video opened as /shorts/:id to the watch page", async () => {
    mockApi((url) => {
      if (url.endsWith(`/videos/${A}`)) return { status: 200, body: detail(false) };
      if (url.includes("/comments")) return page([]);
      if (url.includes("kind=shorts")) return page([]);
      return anonymous(url, {});
    });
    renderApp(`/shorts/${A}`);
    expect(
      await screen.findByRole("heading", { level: 1, name: "Горизонтальное" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("feed")).not.toBeInTheDocument();
  });
});
