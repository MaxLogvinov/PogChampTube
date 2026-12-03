import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { Player } from "../components/player/Player";

// jsdom has no media pipeline: native HLS "is supported", play/pause just fire events.
beforeEach(() => {
  vi.spyOn(HTMLMediaElement.prototype, "canPlayType").mockReturnValue("maybe");
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(function (
    this: HTMLMediaElement,
  ) {
    Object.defineProperty(this, "paused", { value: false, configurable: true });
    this.dispatchEvent(new Event("play"));
    return Promise.resolve();
  });
  vi.spyOn(HTMLMediaElement.prototype, "pause").mockImplementation(function (
    this: HTMLMediaElement,
  ) {
    Object.defineProperty(this, "paused", { value: true, configurable: true });
    this.dispatchEvent(new Event("pause"));
  });
});

const renderPlayer = (onPlaybackStart = vi.fn()) => {
  render(<Player src="/media/v/x/master.m3u8" title="Тест" onPlaybackStart={onPlaybackStart} />);
  return onPlaybackStart;
};

describe("player (MED-09, YouTube-like controls)", () => {
  it("starts from the big play button and toggles with the control bar", async () => {
    const started = renderPlayer();
    await userEvent.click(await screen.findByRole("button", { name: "Смотреть" }));
    expect(started).toHaveBeenCalledOnce();
    expect(screen.getByRole("button", { name: "Пауза (k)" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Пауза (k)" }));
    expect(screen.getByRole("button", { name: "Смотреть (k)" })).toBeInTheDocument();
  });

  it("supports YouTube keyboard shortcuts on the focused player", async () => {
    renderPlayer();
    const player = await screen.findByRole("region", { name: "Видеоплеер: Тест" });
    player.focus();
    fireEvent.keyDown(player, { key: "k" });
    expect(screen.getByRole("button", { name: "Пауза (k)" })).toBeInTheDocument();
    fireEvent.keyDown(player, { key: "m" });
    expect(screen.getByRole("button", { name: "Включить звук (m)" })).toBeInTheDocument();
    fireEvent.keyDown(player, { key: "m" });
    expect(screen.getByRole("button", { name: "Выключить звук (m)" })).toBeInTheDocument();
  });

  it("changes the playback speed from the settings menu", async () => {
    renderPlayer();
    await userEvent.click(await screen.findByRole("button", { name: "Настройки" }));
    const menu = screen.getByRole("menu", { name: "Настройки" });
    await userEvent.click(within(menu).getByRole("menuitem", { name: /Скорость/ }));
    await userEvent.click(screen.getByRole("menuitemradio", { name: "1,5" }));
    expect((document.querySelector("video") as HTMLVideoElement).playbackRate).toBe(1.5);
    await userEvent.click(screen.getByRole("button", { name: "Настройки" }));
    expect(screen.getByRole("menuitem", { name: /Скорость/ })).toHaveTextContent("1,5");
  });

  it("has an accessible seek slider", async () => {
    renderPlayer();
    const slider = await screen.findByRole("slider", { name: "Перемотка" });
    expect(slider).toHaveAttribute("aria-valuetext", "0:00 из 0:00");
    expect(screen.getByRole("slider", { name: "Громкость" })).toBeInTheDocument();
  });
});
