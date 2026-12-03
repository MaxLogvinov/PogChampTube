import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ME, mockApi, renderApp } from "./utils";

const VID = "0b0e7f8e-5c1a-4b2e-9a51-6c0f1f2d3e4f";
const OTHER = { id: "c2", handle: "bob", title: "Bob", avatar_url: null };
const card = {
  id: VID,
  title: "Подозрительное видео",
  duration_s: 61,
  views_count: 10,
  published_at: new Date().toISOString(),
  thumbnail_url: null,
  visibility: "public",
  status: "ready",
  channel: OTHER,
};
const video = {
  ...card,
  description: "",
  failure_reason: null,
  moderation_state: null,
  width: 1280,
  height: 720,
  likes_count: 0,
  comments_count: 0,
  created_at: new Date().toISOString(),
  channel_subscribers: 0,
  hls_url: null,
  can_edit: false,
  viewer_reaction: null,
  viewer_subscribed: false,
};
const queueItem = {
  video: card,
  moderation_state: "ok",
  open_reports: 2,
  reasons: { spam: 2 },
  latest_details: ["<b>не html</b>"],
  last_reported_at: new Date().toISOString(),
};

const as = (role: string) => ({ ...ME, role });
const empty = { status: 200, body: { items: [], next_cursor: null } };

describe("report a video (MOD-01)", () => {
  it("sends the chosen reason and the comment", async () => {
    const calls = mockApi((url) => {
      if (url.endsWith("/auth/me")) return { status: 200, body: ME };
      if (url.endsWith(`/videos/${VID}`)) return { status: 200, body: video };
      if (url.endsWith("/reports")) return { status: 204 };
      if (url.includes("/comments")) return empty;
      return { status: 200, body: [] };
    });
    renderApp(`/watch?v=${VID}`);
    await userEvent.click(await screen.findByRole("button", { name: "Пожаловаться" }));
    const dialog = screen.getByRole("dialog", { name: "Пожаловаться на видео" });
    const send = within(dialog).getByRole("button", { name: "Отправить" });
    expect(send).toBeDisabled(); // a reason is required
    await userEvent.click(within(dialog).getByLabelText("Спам или мошенничество"));
    await userEvent.type(within(dialog).getByLabelText("Подробности"), "реклама казино");
    await userEvent.click(send);
    expect(await screen.findByText("Спасибо! Модераторы проверят видео.")).toBeInTheDocument();
    const report = calls.find((c) => c.url.endsWith("/reports"))!;
    expect(report.init.method).toBe("POST");
    expect(JSON.parse(String(report.init.body))).toEqual({
      reason: "spam",
      details: "реклама казино",
    });
  });

  it("does not offer reporting your own video", async () => {
    mockApi((url) => {
      if (url.endsWith("/auth/me")) return { status: 200, body: ME };
      if (url.endsWith(`/videos/${VID}`))
        return { status: 200, body: { ...video, can_edit: true } };
      if (url.includes("/comments")) return empty;
      return { status: 200, body: [] };
    });
    renderApp(`/watch?v=${VID}`);
    await screen.findByRole("heading", { name: card.title });
    expect(screen.queryByRole("button", { name: "Пожаловаться" })).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Модерация" })).not.toBeInTheDocument();
  });
});

describe("moderation page", () => {
  const staffApi = (role: string) =>
    mockApi((url) => {
      if (url.endsWith("/auth/me")) return { status: 200, body: as(role) };
      if (url.endsWith("/moderation/queue")) return { status: 200, body: [queueItem] };
      if (url.endsWith("/hide")) return { status: 204 };
      return { status: 200, body: [] };
    });

  it("is a 404 for regular users", async () => {
    mockApi((url) => (url.endsWith("/auth/me") ? { status: 200, body: ME } : { status: 200 }));
    renderApp("/moderation");
    expect(await screen.findByRole("heading", { name: "Страница не найдена" })).toBeInTheDocument();
  });

  it("shows the queue to moderators, without the audit log tab", async () => {
    staffApi("moderator");
    renderApp("/moderation");
    expect(await screen.findByText("Спам или мошенничество: 2")).toBeInTheDocument();
    // Reporter comments are shown as text, never as HTML.
    expect(screen.getByText("<b>не html</b>")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Журнал действий" })).not.toBeInTheDocument();
  });

  it("gives admins the audit log tab", async () => {
    staffApi("admin");
    renderApp("/moderation");
    expect(await screen.findByRole("button", { name: "Журнал действий" })).toBeInTheDocument();
  });

  it("hides a video with a reason", async () => {
    const calls = staffApi("moderator");
    renderApp("/moderation");
    await userEvent.click(await screen.findByRole("button", { name: "Скрыть видео" }));
    const dialog = screen.getByRole("dialog", { name: "Скрыть видео?" });
    await userEvent.type(within(dialog).getByLabelText("Причина"), "спам");
    await userEvent.click(within(dialog).getByRole("button", { name: "Скрыть" }));
    const hide = await vi.waitFor(() => {
      const call = calls.find((c) => c.url.endsWith(`/videos/${VID}/hide`));
      if (!call) throw new Error("not sent yet");
      return call;
    });
    expect(JSON.parse(String(hide.init.body))).toEqual({ reason: "спам" });
  });
});
