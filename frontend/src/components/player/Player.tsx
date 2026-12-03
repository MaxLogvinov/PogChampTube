import type Hls from "hls.js";
import {
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";

import { formatDuration } from "../../lib/format";
import {
  CheckIcon,
  ChevronRightIcon,
  ExitFullscreenIcon,
  FullscreenIcon,
  PauseIcon,
  PlayIcon,
  SettingsIcon,
  VolumeIcon,
  VolumeLowIcon,
  VolumeMuteIcon,
} from "../ui/icons";
import styles from "./Player.module.css";

interface Level {
  index: number;
  height: number;
}

interface Props {
  src: string;
  poster?: string | null;
  title: string;
  onPlaybackStart?: () => void;
  /** Shorts: a 9:16 frame that starts muted on its own and loops, like on YouTube. */
  vertical?: boolean;
}

type Menu = null | "main" | "quality" | "speed";

const SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];
const HIDE_AFTER_MS = 2500;
const VOLUME_KEY = "pct-volume";

const clock = (s: number) => formatDuration(Math.floor(Number.isFinite(s) ? s : 0));
const speedLabel = (s: number) => (s === 1 ? "Обычная" : String(s).replace(".", ","));

function savedVolume(): { volume: number; muted: boolean } {
  try {
    const raw = JSON.parse(localStorage.getItem(VOLUME_KEY) ?? "null") as {
      volume?: unknown;
      muted?: unknown;
    } | null;
    const volume = typeof raw?.volume === "number" ? Math.min(1, Math.max(0, raw.volume)) : 1;
    return { volume, muted: raw?.muted === true };
  } catch {
    return { volume: 1, muted: false }; // storage blocked: defaults
  }
}

/**
 * HLS player (ADR-0004) with YouTube-like controls: red progress bar with buffered range and
 * hover time, play/pause, volume slider, time, settings (speed, quality), fullscreen,
 * auto-hiding controls and YouTube's keyboard shortcuts (k/space, j/l, ←/→, ↑/↓, m, f).
 * hls.js is imported lazily (not in the main bundle); Safari uses native HLS.
 */
export function Player({ src, poster, title, onPlaybackStart, vertical = false }: Props) {
  const rootRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const hlsRef = useRef<Hls | null>(null);
  const hideTimerRef = useRef<number | undefined>(undefined);

  const [levels, setLevels] = useState<Level[]>([]);
  const [selected, setSelected] = useState(-1); // -1 = auto
  const [playingHeight, setPlayingHeight] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [paused, setPaused] = useState(true);
  const [started, setStarted] = useState(false);
  const [waiting, setWaiting] = useState(false);
  const [time, setTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [buffered, setBuffered] = useState(0);
  const [initialVolume] = useState(savedVolume);
  const [volume, setVolume] = useState(initialVolume.volume);
  const [muted, setMuted] = useState(vertical || initialVolume.muted);
  const [speed, setSpeed] = useState(1);
  const [menu, setMenu] = useState<Menu>(null);
  const [fullscreen, setFullscreen] = useState(false);
  const [controlsShown, setControlsShown] = useState(true);
  const [hover, setHover] = useState<{ x: number; time: number } | null>(null);

  // --- media source ---
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    let cancelled = false;

    (async () => {
      const { default: HlsLib } = await import("hls.js");
      if (cancelled) return;
      if (!HlsLib.isSupported()) {
        if (video.canPlayType("application/vnd.apple.mpegurl")) video.src = src;
        else setError("Браузер не поддерживает воспроизведение этого видео");
        return;
      }
      const hls = new HlsLib({ enableWorker: true, capLevelToPlayerSize: true });
      hlsRef.current = hls;
      hls.on(HlsLib.Events.MANIFEST_PARSED, (_e, data) => {
        setLevels(
          data.levels
            .map((l, index) => ({ index, height: l.height }))
            .sort((a, b) => b.height - a.height),
        );
      });
      hls.on(HlsLib.Events.LEVEL_SWITCHED, (_e, data) => {
        setPlayingHeight(hls.levels[data.level]?.height ?? null);
      });
      hls.on(HlsLib.Events.ERROR, (_e, data) => {
        if (!data.fatal) return;
        if (data.type === HlsLib.ErrorTypes.NETWORK_ERROR) {
          // 404 from media-auth means access was revoked or the video is gone.
          setError("Видео недоступно");
          hls.destroy();
        } else if (data.type === HlsLib.ErrorTypes.MEDIA_ERROR) {
          hls.recoverMediaError();
        } else {
          setError("Не удалось воспроизвести видео");
          hls.destroy();
        }
      });
      hls.loadSource(src);
      hls.attachMedia(video);
    })().catch(() => setError("Не удалось загрузить плеер"));

    return () => {
      cancelled = true;
      hlsRef.current?.destroy();
      hlsRef.current = null;
    };
  }, [src]);

  // Volume and mute live on the element; remembered between videos like on YouTube.
  useEffect(() => {
    const video = videoRef.current;
    if (!video) return;
    video.volume = volume;
    video.muted = muted;
    if (vertical) return; // Shorts always start muted: do not overwrite the preference
    try {
      localStorage.setItem(VOLUME_KEY, JSON.stringify({ volume, muted }));
    } catch {
      /* storage blocked: the setting still applies to this video */
    }
  }, [volume, muted, vertical]);

  useEffect(() => {
    const onChange = () => setFullscreen(document.fullscreenElement === rootRef.current);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  useEffect(() => () => window.clearTimeout(hideTimerRef.current), []);

  // --- controls visibility: hidden after a moment of stillness while playing ---
  const poke = useCallback(() => {
    setControlsShown(true);
    window.clearTimeout(hideTimerRef.current);
    hideTimerRef.current = window.setTimeout(() => setControlsShown(false), HIDE_AFTER_MS);
  }, []);
  const showControls = !started || paused || menu !== null || controlsShown;

  // --- actions ---
  const togglePlay = () => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused || video.ended) void video.play().catch(() => undefined);
    else video.pause();
  };
  const seekTo = (t: number) => {
    const video = videoRef.current;
    if (!video || !Number.isFinite(video.duration)) return;
    video.currentTime = Math.min(Math.max(0, t), video.duration);
    setTime(video.currentTime);
  };
  const changeVolume = (v: number) => {
    setVolume(Math.min(1, Math.max(0, v)));
    setMuted(v <= 0);
  };
  const toggleFullscreen = () => {
    if (document.fullscreenElement) void document.exitFullscreen().catch(() => undefined);
    else void rootRef.current?.requestFullscreen?.().catch(() => undefined);
  };
  const chooseQuality = (index: number) => {
    // Immediate switch (buffer flushed and refilled), like YouTube; -1 = adaptive (MED-09).
    if (hlsRef.current) hlsRef.current.currentLevel = index;
    setSelected(index);
    setMenu(null);
  };
  const chooseSpeed = (s: number) => {
    if (videoRef.current) videoRef.current.playbackRate = s;
    setSpeed(s);
    setMenu(null);
  };

  const closeMenu = () => setMenu(null);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    // Inside the settings menu, the keys belong to the menu buttons.
    if (menu && e.key !== "Escape") return;
    const video = videoRef.current;
    const actions: Record<string, () => void> = {
      " ": togglePlay,
      k: togglePlay,
      j: () => seekTo((video?.currentTime ?? 0) - 10),
      l: () => seekTo((video?.currentTime ?? 0) + 10),
      ArrowLeft: () => seekTo((video?.currentTime ?? 0) - 5),
      ArrowRight: () => seekTo((video?.currentTime ?? 0) + 5),
      ArrowUp: () => changeVolume((muted ? 0 : volume) + 0.05),
      ArrowDown: () => changeVolume((muted ? 0 : volume) - 0.05),
      m: () => setMuted(!muted),
      f: toggleFullscreen,
      Home: () => seekTo(0),
      End: () => seekTo(video?.duration ?? 0),
      Escape: closeMenu,
    };
    const action = actions[e.key.length === 1 ? e.key.toLowerCase() : e.key];
    if (!action) return;
    // Buttons handle Space/Enter themselves; the progress bar handles its own arrows.
    const onButton = (e.target as HTMLElement).closest("button");
    if (onButton && (e.key === " " || e.key === "Enter")) return;
    e.preventDefault();
    action();
    poke();
  };

  // --- progress bar: click / drag to seek, hover shows the time ---
  const barRef = useRef<HTMLDivElement>(null);
  const timeAt = (clientX: number) => {
    const rect = barRef.current?.getBoundingClientRect();
    if (!rect || !duration) return { x: 0, time: 0 };
    const x = Math.min(Math.max(0, clientX - rect.left), rect.width);
    return { x, time: (x / rect.width) * duration };
  };
  const onBarPointer = (e: PointerEvent<HTMLDivElement>) => {
    const point = timeAt(e.clientX);
    setHover(point);
    if (e.type === "pointerdown") {
      e.currentTarget.setPointerCapture(e.pointerId);
      seekTo(point.time);
    } else if (e.buttons === 1) {
      seekTo(point.time);
    }
  };

  const qualityText =
    selected === -1
      ? playingHeight
        ? `Авто (${playingHeight}p)`
        : "Авто"
      : `${levels.find((l) => l.index === selected)?.height}p`;
  const percent = (t: number) => (duration ? `${(Math.min(t, duration) / duration) * 100}%` : "0%");
  const VolumeGlyph =
    muted || volume === 0 ? VolumeMuteIcon : volume < 0.5 ? VolumeLowIcon : VolumeIcon;

  return (
    <div
      ref={rootRef}
      className={[
        styles.player,
        vertical ? styles.vertical : "",
        showControls ? "" : styles.idle,
        fullscreen ? styles.fullscreen : "",
      ].join(" ")}
      // The player is one keyboard stop, like YouTube's: shortcuts work once it has focus.
      tabIndex={0}
      role="region"
      aria-label={`Видеоплеер: ${title}`}
      onKeyDown={onKeyDown}
      onPointerMove={poke}
      onPointerLeave={() => !paused && setControlsShown(false)}
    >
      <video
        ref={videoRef}
        className={styles.video}
        playsInline
        poster={poster ?? undefined}
        aria-label={title}
        autoPlay={vertical}
        muted={muted}
        loop={vertical}
        onClick={togglePlay}
        onDoubleClick={toggleFullscreen}
        onPlay={() => {
          setPaused(false);
          setStarted(true);
          poke();
          onPlaybackStart?.();
        }}
        onPause={() => setPaused(true)}
        onWaiting={() => setWaiting(true)}
        onPlaying={() => setWaiting(false)}
        onCanPlay={() => setWaiting(false)}
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration)}
        onDurationChange={(e) => setDuration(e.currentTarget.duration)}
        onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
        onProgress={(e) => {
          const b = e.currentTarget.buffered;
          setBuffered(b.length ? b.end(b.length - 1) : 0);
        }}
        onVolumeChange={(e) => setMuted(e.currentTarget.muted)}
      />

      {waiting && !error && <div className={styles.spinner} aria-hidden="true" />}

      {!started && !error && (
        <button type="button" className={styles.bigPlay} aria-label="Смотреть" onClick={togglePlay}>
          <PlayIcon width={36} height={36} />
        </button>
      )}

      {error && (
        <div className={styles.error} role="alert">
          {error}
        </div>
      )}

      {!error && (
        <div className={styles.controls}>
          <div
            ref={barRef}
            className={styles.progress}
            role="slider"
            tabIndex={0}
            aria-label="Перемотка"
            aria-valuemin={0}
            aria-valuemax={Math.floor(duration) || 0}
            aria-valuenow={Math.floor(time)}
            aria-valuetext={`${clock(time)} из ${clock(duration)}`}
            onPointerDown={onBarPointer}
            onPointerMove={onBarPointer}
            onPointerLeave={() => setHover(null)}
          >
            <div className={styles.track}>
              <div className={styles.buffered} style={{ width: percent(buffered) }} />
              {hover && <div className={styles.hovered} style={{ width: `${hover.x}px` }} />}
              <div className={styles.played} style={{ width: percent(time) }} />
            </div>
            <div className={styles.scrubber} style={{ left: percent(time) }} />
            {hover && (
              <div className={styles.tooltip} style={{ left: `${hover.x}px` }}>
                {clock(hover.time)}
              </div>
            )}
          </div>

          <div className={styles.bar}>
            <div className={styles.left}>
              <button
                type="button"
                className={styles.button}
                aria-label={paused ? "Смотреть (k)" : "Пауза (k)"}
                onClick={togglePlay}
              >
                {paused ? <PlayIcon /> : <PauseIcon />}
              </button>
              <div className={styles.volume}>
                <button
                  type="button"
                  className={styles.button}
                  aria-label={muted ? "Включить звук (m)" : "Выключить звук (m)"}
                  onClick={() => setMuted(!muted)}
                >
                  <VolumeGlyph />
                </button>
                <input
                  className={styles.volumeSlider}
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={muted ? 0 : volume}
                  aria-label="Громкость"
                  onChange={(e) => changeVolume(Number(e.target.value))}
                  style={{ "--fill": `${(muted ? 0 : volume) * 100}%` } as CSSProperties}
                />
              </div>
              <span className={styles.time}>
                {clock(time)} / {clock(duration)}
              </span>
            </div>
            <div className={styles.right}>
              <button
                type="button"
                className={`${styles.button} ${menu ? styles.gearOpen : ""}`}
                aria-label="Настройки"
                aria-expanded={menu !== null}
                onClick={() => setMenu(menu ? null : "main")}
              >
                <SettingsIcon />
              </button>
              <button
                type="button"
                className={styles.button}
                aria-label={fullscreen ? "Выйти из полноэкранного режима (f)" : "Во весь экран (f)"}
                onClick={toggleFullscreen}
              >
                {fullscreen ? <ExitFullscreenIcon /> : <FullscreenIcon />}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Positioned against the whole player: its height limits the menu, not the bar. */}
      {menu && !error && (
        <div className={styles.menu} role="menu" aria-label="Настройки">
          {menu === "main" && (
            <>
              <button
                type="button"
                role="menuitem"
                className={styles.menuItem}
                onClick={() => setMenu("speed")}
              >
                <span>Скорость</span>
                <span className={styles.menuValue}>
                  {speedLabel(speed)} <ChevronRightIcon />
                </span>
              </button>
              {levels.length > 0 && (
                <button
                  type="button"
                  role="menuitem"
                  className={styles.menuItem}
                  aria-label={`Качество: ${qualityText}`}
                  onClick={() => setMenu("quality")}
                >
                  <span>Качество</span>
                  <span className={styles.menuValue}>
                    {qualityText} <ChevronRightIcon />
                  </span>
                </button>
              )}
            </>
          )}
          {menu === "speed" && (
            <SubMenu title="Скорость" onBack={() => setMenu("main")}>
              {SPEEDS.map((s) => (
                <Choice key={s} checked={speed === s} onClick={() => chooseSpeed(s)}>
                  {speedLabel(s)}
                </Choice>
              ))}
            </SubMenu>
          )}
          {menu === "quality" && (
            <SubMenu title="Качество" onBack={() => setMenu("main")}>
              {[{ index: -1, height: 0 }, ...levels].map((l) => (
                <Choice
                  key={l.index}
                  checked={selected === l.index}
                  onClick={() => chooseQuality(l.index)}
                >
                  {l.index === -1 ? "Авто" : `${l.height}p`}
                </Choice>
              ))}
            </SubMenu>
          )}
        </div>
      )}
    </div>
  );
}

function SubMenu({
  title,
  onBack,
  children,
}: {
  title: string;
  onBack: () => void;
  children: ReactNode;
}) {
  return (
    <>
      <button type="button" className={styles.menuBack} onClick={onBack}>
        <span aria-hidden="true">‹</span> {title}
      </button>
      {children}
    </>
  );
}

function Choice({
  checked,
  onClick,
  children,
}: {
  checked: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      role="menuitemradio"
      aria-checked={checked}
      className={styles.menuItem}
      onClick={onClick}
    >
      <span className={styles.check}>{checked && <CheckIcon />}</span>
      <span className={styles.choiceLabel}>{children}</span>
    </button>
  );
}
