import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { formatCount, formatDuration, formatViews, timeAgo } from "../lib/format";
import { ME, anonymous, mockApi, renderApp } from "./utils";

const VID = "0b0e7f8e-5c1a-4b2e-9a51-6c0f1f2d3e4f";

const video = (over: Record<string, unknown> = {}) => ({
  id: VID,
  title: "Мой ролик",
  description: "",
  visibility: "public",
  status: "ready",
  failure_reason: null,
  moderation_state: null,
  duration_s: 65,
  width: 1280,
  height: 720,
  views_count: 1234,
  likes_count: 0,
  comments_count: 0,
  published_at: new Date().toISOString(),
  created_at: new Date().toISOString(),
  channel: ME.channel,
  hls_url: null,
  thumbnail_url: null,
  can_edit: false,
  ...over,
});

describe("format", () => {
  it("formats durations, counts, views and relative time", () => {
    expect(formatDuration(65)).toBe("1:05");
    expect(formatDuration(3723)).toBe("1:02:03");
    expect(formatCount(999)).toBe("999");
    expect(formatCount(1200)).toBe("1,2 тыс.");
    expect(formatViews(1)).toBe("1 просмотр");
    expect(formatViews(3)).toBe("3 просмотра");
    expect(formatViews(11)).toBe("11 просмотров");
    const now = new Date("2026-12-02T12:00:00Z");
    expect(timeAgo("2026-11-29T12:00:00Z", now)).toBe("3 дня назад");
    expect(timeAgo("2026-12-02T11:59:30Z", now)).toBe("только что");
  });
});

describe("watch page", () => {
  it("shows the not-found page for an invisible video (404)", async () => {
    mockApi((url) =>
      url.includes(`/videos/${VID}`)
        ? { status: 404, body: { error: { code: "not_found", message: "" } } }
        : anonymous(url, {}),
    );
    renderApp(`/watch?v=${VID}`);
    expect(await screen.findByText("Страница не найдена")).toBeInTheDocument();
  });

  it("shows the processing status to the owner instead of a player", async () => {
    mockApi((url) =>
      url.includes(`/videos/${VID}`)
        ? { status: 200, body: video({ status: "processing", can_edit: true }) }
        : anonymous(url, {}),
    );
    renderApp(`/watch?v=${VID}`);
    expect(await screen.findByRole("status")).toHaveTextContent("Видео обрабатывается");
    expect(screen.getByRole("heading", { name: "Мой ролик" })).toBeInTheDocument();
  });

  it("renders title and description as text, never as HTML", async () => {
    const evil = '<img src=x onerror="alert(1)">';
    mockApi((url) =>
      url.includes(`/videos/${VID}`)
        ? { status: 200, body: video({ title: evil, description: evil }) }
        : anonymous(url, {}),
    );
    const { container } = renderApp(`/watch?v=${VID}`);
    expect(await screen.findByRole("heading", { name: evil })).toBeInTheDocument();
    expect(container.querySelector("img[src='x']")).toBeNull();
  });

  it("rejects a malformed id without calling the API", async () => {
    const calls = mockApi(anonymous);
    renderApp("/watch?v=../../etc/passwd");
    expect(await screen.findByText("Страница не найдена")).toBeInTheDocument();
    expect(calls.some((c) => c.url.includes("/videos/"))).toBe(false);
  });
});

describe("upload page", () => {
  it("sends anonymous visitors to sign in", async () => {
    mockApi(anonymous);
    renderApp("/upload");
    expect(await screen.findByRole("heading", { name: "Вход" })).toBeInTheDocument();
  });

  it("offers drag and drop and a file picker to a signed-in user", async () => {
    mockApi((url) => (url.endsWith("/auth/me") ? { status: 200, body: ME } : { status: 404 }));
    renderApp("/upload");
    expect(await screen.findByText("Перетащите файл сюда")).toBeInTheDocument();
    expect(screen.getByLabelText("Выбрать видеофайл")).toHaveAttribute("accept", "video/*");
  });
});
