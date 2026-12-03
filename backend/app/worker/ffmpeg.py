"""The ONLY place that runs ffprobe/ffmpeg (CLAUDE.md invariant 9, threat model E1–E3).

Every invocation:
- is an argument list (never a shell string), with an empty environment (no secrets for a
  compromised decoder to read) and stdin closed;
- reads input only through `-protocol_whitelist file,pipe` AND `-format_whitelist` of real
  video containers. The protocol whitelist alone is not enough: `file` must be allowed for
  the input itself, and an HLS/concat playlist disguised as a video would then read any local
  file (e.g. /proc/self/environ). The format whitelist rejects such playlists outright;
- has a hard timeout; on expiry the process is killed.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

logger = logging.getLogger(__name__)

FORMAT_WHITELIST = "mov,mp4,m4a,3gp,matroska,webm,avi,flv,mpegts,ogg"
# Decoders allowed to touch untrusted data (defence in depth for threat E2): mainstream video
# and audio codecs, plus mjpeg/png for cover art embedded in MP4/MKV.
CODEC_WHITELIST = (
    "h264,hevc,vp8,vp9,av1,libdav1d,mpeg4,mpeg2video,mpeg1video,"
    "aac,mp3,mp3float,opus,libopus,vorbis,ac3,ac3_fixed,eac3,flac,alac,"
    "pcm_s16le,pcm_s24le,pcm_f32le,mjpeg,png"
)
SAFE_INPUT = [
    "-protocol_whitelist", "file,pipe",
    "-format_whitelist", FORMAT_WHITELIST,
    "-codec_whitelist", CODEC_WHITELIST,
]  # fmt: skip
PROBE_TIMEOUT_S = 60
MAX_STREAMS = 16


class ContentError(Exception):
    """The file itself is unacceptable. Not retried; `user_message` is shown to the owner
    (never ffmpeg's stderr, paths or other internals — WRK-12)."""

    def __init__(self, user_message: str, detail: str = "") -> None:
        super().__init__(detail or user_message)
        self.user_message = user_message


NOT_A_VIDEO = "Файл не является поддерживаемым видео"


async def run(args: list[str], *, timeout_s: float) -> bytes:
    """Run a tool safely (argument list, no shell); return stdout.
    Raises ContentError on failure or timeout."""
    if args[0] not in {"ffmpeg", "ffprobe"}:  # not an assert: must hold even under -O
        raise ValueError("only ffmpeg/ffprobe may be run")
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env={},
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
    except asyncio.CancelledError:  # worker shutdown: never leave ffmpeg running
        proc.kill()
        await proc.wait()
        raise
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise ContentError(
            "Обработка видео заняла слишком много времени", f"{args[0]} timed out"
        ) from None
    if proc.returncode != 0:
        # stderr goes to the log only, truncated; the user gets a generic message.
        tail = stderr[-2000:].decode(errors="replace")
        logger.info("%s failed (%s): %s", args[0], proc.returncode, tail)
        raise ContentError(NOT_A_VIDEO, f"{args[0]} exited with {proc.returncode}")
    return stdout


@dataclass(frozen=True)
class ProbeResult:
    format_names: frozenset[str]
    duration_s: float
    width: int
    height: int
    fps: float
    video_index: int  # absolute stream index of the real video (not cover art)
    audio_index: int | None  # first audio stream, if any
    stream_count: int


def _fps(rate: str | None) -> float:
    try:
        return float(Fraction(rate)) if rate and rate != "0/0" else 0.0
    except (ValueError, ZeroDivisionError):
        return 0.0


def _rotation(stream: dict[str, object]) -> int:
    """Display rotation in degrees, normalised to 0/90/180/270.

    Only the display matrix counts: that is what ffmpeg's autorotate applies while
    transcoding, so sizes computed from anything else (e.g. a legacy `rotate` tag) would
    disagree with the output. The value comes from an untrusted file: anything that is not a
    finite number means "no rotation"."""
    side = stream.get("side_data_list")
    if not isinstance(side, list):
        return 0
    for item in side:
        if isinstance(item, dict) and "rotation" in item:
            try:
                degrees = float(str(item["rotation"]))
            except ValueError:
                return 0
            return round(degrees / 90) * 90 % 360 if math.isfinite(degrees) else 0
    return 0


async def probe(path: Path) -> ProbeResult:
    out = await run(
        [
            "ffprobe", "-v", "error", *SAFE_INPUT,
            "-print_format", "json", "-show_format", "-show_streams",
            "-i", str(path),
        ],
        timeout_s=PROBE_TIMEOUT_S,
    )  # fmt: skip
    try:
        data = json.loads(out)
        streams = data.get("streams", [])
        fmt = data["format"]
    except (ValueError, KeyError) as exc:
        raise ContentError(NOT_A_VIDEO, "unparsable ffprobe output") from exc
    # Cover art in MP4/MKV is a "video" stream too; it is not the video.
    videos = [
        s for s in streams
        if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
    ]  # fmt: skip
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    if not videos:
        raise ContentError(NOT_A_VIDEO, "no video stream")
    v = videos[0]
    try:
        duration = float(fmt.get("duration") or v.get("duration") or 0)
    except ValueError:
        duration = 0.0
    width, height = int(v.get("width") or 0), int(v.get("height") or 0)
    if _rotation(v) in (90, 270):
        # Phones store portrait video as landscape frames + a display matrix. ffmpeg
        # auto-rotates while transcoding, so all sizes must use the displayed orientation.
        width, height = height, width
    return ProbeResult(
        format_names=frozenset(str(fmt.get("format_name", "")).split(",")),
        duration_s=duration,
        width=width,
        height=height,
        fps=_fps(v.get("avg_frame_rate")) or _fps(v.get("r_frame_rate")),
        video_index=int(v.get("index", 0)),
        audio_index=int(audios[0].get("index", 0)) if audios else None,
        stream_count=len(streams),
    )


def validate(p: ProbeResult, *, max_duration_s: int, max_dimension_px: int, max_fps: float) -> None:
    """Reject files we will not process (WRK-03…WRK-05). Messages are shown to the owner."""
    if not p.format_names & set(FORMAT_WHITELIST.split(",")):
        raise ContentError(NOT_A_VIDEO, f"format {sorted(p.format_names)}")
    if p.stream_count > MAX_STREAMS:  # pathological files with thousands of streams
        raise ContentError(NOT_A_VIDEO, f"{p.stream_count} streams")
    if p.width <= 0 or p.height <= 0 or p.duration_s <= 0:
        raise ContentError(NOT_A_VIDEO, "empty or zero-sized video")
    if p.duration_s > max_duration_s:
        raise ContentError(f"Видео слишком длинное: максимум {max_duration_s // 60} минут")
    if max(p.width, p.height) > max_dimension_px:
        raise ContentError(f"Слишком большое разрешение: максимум {max_dimension_px} px по стороне")
    if p.fps > max_fps:
        raise ContentError(f"Слишком высокая частота кадров: максимум {max_fps:g} кадров/с")


@dataclass(frozen=True)
class Variant:
    name: str  # directory name, also the quality label: "360p", "720p"
    short_side: int
    video_kbps: int
    audio_kbps: int


VARIANTS = (Variant("360p", 360, 800, 96), Variant("720p", 720, 2800, 128))
SEGMENT_S = 6


def output_size(width: int, height: int, short_side: int) -> tuple[int, int]:
    """Scale so the short side is `short_side` (never upscaled), both sides even."""
    short = min(width, height)
    target = min(short_side, short)
    scale = target / short
    w, h = round(width * scale / 2) * 2, round(height * scale / 2) * 2
    return max(w, 2), max(h, 2)


def variants_for(p: ProbeResult) -> list[Variant]:
    """360p always (smaller if the source is); 720p only without upscaling (WRK-02)."""
    short = min(p.width, p.height)
    return [v for v in VARIANTS if v.short_side == 360 or short >= v.short_side]


async def transcode_variant(
    src: Path,
    out_dir: Path,
    p: ProbeResult,
    v: Variant,
    *,
    max_duration_s: int,
    timeout_s: float,
) -> tuple[int, int]:
    out_dir.mkdir(parents=True, exist_ok=True)  # noqa: ASYNC240 - local scratch dir, instant
    w, h = output_size(p.width, p.height, v.short_side)
    args = [
        "ffmpeg", "-nostdin", "-y", "-v", "error", *SAFE_INPUT, "-i", str(src),
        # Never trust container headers about duration: cap the output too (threat D2).
        "-t", str(max_duration_s),
        # Absolute indexes from ffprobe: cover art stored before the video is never picked.
        "-map", f"0:{p.video_index}",
        *(["-map", f"0:{p.audio_index}"] if p.audio_index is not None else []),
        "-vf", f"scale={w}:{h}", "-pix_fmt", "yuv420p",
        # Containers can lie about the frame rate (VFR, dense timestamps): cap the output.
        "-fpsmax", "60",
        "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high",
        "-b:v", f"{v.video_kbps}k", "-maxrate", f"{int(v.video_kbps * 1.07)}k",
        "-bufsize", f"{int(v.video_kbps * 1.5)}k",
        # Keyframe every segment: clean cuts and quality switching on segment boundaries.
        "-force_key_frames", f"expr:gte(t,n_forced*{SEGMENT_S})", "-sc_threshold", "0",
        "-c:a", "aac", "-b:a", f"{v.audio_kbps}k", "-ac", "2", "-ar", "48000",
        "-f", "hls", "-hls_time", str(SEGMENT_S), "-hls_playlist_type", "vod",
        "-hls_segment_filename", str(out_dir / "seg_%05d.ts"),
        str(out_dir / "index.m3u8"),
    ]  # fmt: skip
    await run(args, timeout_s=timeout_s)
    return w, h


async def thumbnail(
    src: Path,
    dest: Path,
    at_s: float,
    *,
    video_index: int,
    portrait: bool = False,
    timeout_s: float = 120,
) -> None:
    """A 1280x720 cover, or 720x1280 for Shorts; the frame is letterboxed, never cropped."""
    w, h = (720, 1280) if portrait else (1280, 720)
    await run(
        [
            "ffmpeg", "-nostdin", "-y", "-v", "error", *SAFE_INPUT,
            "-ss", f"{at_s:.2f}", "-i", str(src), "-map", f"0:{video_index}", "-frames:v", "1",
            "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color=black",
            "-q:v", "3", str(dest),
        ],
        timeout_s=timeout_s,
    )  # fmt: skip


def master_playlist(entries: list[tuple[Variant, int, int]]) -> str:
    lines = ["#EXTM3U", "#EXT-X-VERSION:3"]
    for v, w, h in entries:
        bandwidth = (v.video_kbps + v.audio_kbps) * 1000 * 11 // 10
        lines.append(f'#EXT-X-STREAM-INF:BANDWIDTH={bandwidth},RESOLUTION={w}x{h},NAME="{v.name}"')
        lines.append(f"{v.name}/index.m3u8")
    return "\n".join(lines) + "\n"


# --- demo content (scripts/seed.py): generated locally, never from user input ---

DEMO_PATTERNS = {
    "testsrc2": "testsrc2=rate=25",
    "bars": "smptehdbars=rate=25",
    "mandelbrot": "mandelbrot=rate=25",
    "life": "life=rate=25:mold=10:ratio=0.1:death_color=#202040:life_color=#40c0ff",
    "rgb": "rgbtestsrc=rate=25",
    "gradient": "gradients=rate=25:speed=0.02",
}
DEMO_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


async def generate_demo_video(
    dest: Path,
    *,
    pattern: str,
    caption: str,
    hue: int,
    tone_hz: int,
    duration_s: int,
    vertical: bool = False,
) -> None:
    """A synthetic test-pattern clip with a caption and a sine tone. Only lavfi generators
    (no input file, no protocol access), so nothing untrusted is decoded here. The caption
    goes through a text file with expansion off: no filter-graph escaping to get wrong.
    lavfi is the one input format outside FORMAT_WHITELIST: the graph is built only from the
    constants above and integers, and the protocol whitelist still applies."""
    size = "720x1280" if vertical else "1280x720"  # vertical clips are Shorts
    caption_file = dest.with_suffix(".txt")
    caption_file.write_text(caption, encoding="utf-8")
    video = (
        f"{DEMO_PATTERNS[pattern]}:size={size},hue=h={int(hue)},"
        f"drawtext=fontfile={DEMO_FONT}:textfile={caption_file}:expansion=none:"
        f"fontsize={40 if vertical else 52}:"
        "fontcolor=white:box=1:boxcolor=black@0.55:boxborderw=24:"
        "x=(w-text_w)/2:y=h-text_h-80"
    )
    try:
        await run(
            [
                "ffmpeg", "-nostdin", "-y", "-v", "error",
                "-protocol_whitelist", "file,pipe", "-f", "lavfi", "-i", video,
                "-protocol_whitelist", "file,pipe", "-f", "lavfi",
                "-i", f"sine=frequency={int(tone_hz)}:sample_rate=48000",
                "-t", str(int(duration_s)), "-shortest",
                # Few threads: x264 allocates per thread, the seed container has 512 MB.
                "-c:v", "libx264", "-preset", "veryfast", "-threads", "2", "-pix_fmt", "yuv420p",
                "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", str(dest),
            ],
            timeout_s=120,
        )  # fmt: skip
    finally:
        caption_file.unlink(missing_ok=True)
