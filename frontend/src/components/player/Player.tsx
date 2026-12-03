import type Hls from "hls.js";
import { useEffect, useRef, useState } from "react";

import { CheckIcon, SettingsIcon } from "../ui/icons";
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

/**
 * HLS player (ADR-0004): hls.js where MSE exists, native HLS in Safari.
 * hls.js is imported lazily so it is not part of the main bundle.
 * Quality menu: "Авто" (ABR) or a fixed rendition; switching does not reload the page.
 */
export function Player({ src, poster, title, onPlaybackStart, vertical = false }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const hlsRef = useRef<Hls | null>(null);
  const [levels, setLevels] = useState<Level[]>([]);
  const [selected, setSelected] = useState(-1); // -1 = auto
  const [playing, setPlaying] = useState<number | null>(null); // height being played
  const [menuOpen, setMenuOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);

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
        setPlaying(hls.levels[data.level]?.height ?? null);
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

  const choose = (index: number) => {
    const hls = hlsRef.current;
    if (hls) {
      // Immediate switch (buffer is flushed and refilled in the new quality), like YouTube;
      // -1 returns to adaptive bitrate. No page reload (MED-09).
      hls.currentLevel = index;
    }
    setSelected(index);
    setMenuOpen(false);
  };

  const label = (l: Level) => `${l.height}p`;
  const current =
    selected === -1
      ? playing
        ? `Авто (${playing}p)`
        : "Авто"
      : `${levels.find((l) => l.index === selected)?.height}p`;

  return (
    <div className={`${styles.player} ${vertical ? styles.vertical : ""}`}>
      <video
        ref={videoRef}
        className={styles.video}
        controls
        playsInline
        autoPlay={vertical}
        muted={vertical}
        loop={vertical}
        poster={poster ?? undefined}
        aria-label={title}
        onPlay={onPlaybackStart}
      />
      {error && (
        <div className={styles.error} role="alert">
          {error}
        </div>
      )}
      {levels.length > 0 && !error && (
        <div className={styles.quality}>
          <button
            type="button"
            className={styles.qualityButton}
            aria-label={`Качество: ${current}`}
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen(!menuOpen)}
          >
            <SettingsIcon />
            <span>{current}</span>
          </button>
          {menuOpen && (
            <div className={styles.menu} role="menu" aria-label="Качество">
              {[{ index: -1, height: 0 }, ...levels].map((l) => (
                <button
                  key={l.index}
                  type="button"
                  role="menuitemradio"
                  aria-checked={selected === l.index}
                  className={styles.menuItem}
                  onClick={() => choose(l.index)}
                >
                  <span className={styles.check}>{selected === l.index && <CheckIcon />}</span>
                  {l.index === -1 ? "Авто" : label(l)}
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
