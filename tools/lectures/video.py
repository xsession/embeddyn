"""A lecture's video: every slide of ``docs/lectures/NN-name/slides.md`` on screen while its ``Note:`` is spoken.

    python tools/lectures/video.py docs/lectures/01-cosimulation [--work DIR] [--size 1280x720] [--crf 30]

Writes ``docs/lectures/NN-name/video/lecture-NN.mp4`` (H.264, AAC narration, a subtitle track and a chapter per
slide) with ``lecture-NN.vtt`` beside it, and ``slides.pdf`` from the same pictures when ``--pdf`` is given.
The slides are drawn by a headless Firefox (geckodriver: $GECKODRIVER or on the PATH); the narration is Piper or
espeak-ng as for the tutorial videos (tools/tutorial_video/rec.py: EMBEDDYN_PIPER, EMBEDDYN_PIPER_VOICE,
EMBEDDYN_PIPER_SPEED, EMBEDDYN_TTS). Needs ffmpeg.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "tutorial_video"))
import slides  # noqa: E402
from rec import Voice  # noqa: E402

SPOKEN = [  # how the voice should say what the notes write
    (r"\bembeddyn\b", "embed dyne"), (r"\bRenode\b", "Re-node"), (r"\bngspice\b", "N G spice"),
    (r"\bMuJoCo\b", "mu joco"), (r"\bFMUs?\b", lambda m: "F M U" + ("s" if m.group(0).endswith("s") else "")),
    (r"\bFMI\b", "F M I"), (r"\bYAML\b", "yammel"), (r"\b(\w+)\.yaml\b", r"\1 dot yammel"), (r"\.py\b", " dot pie"),
    (r"\bCLI\b", "C L I"), (r"\bGUI\b", "G U I"), (r"\bPID\b", "P I D"), (r"\bLQR\b", "L Q R"), (r"\bLQI\b", "L Q I"),
    (r"\bIMC\b", "I M C"), (r"\bBLDC\b", "B L D C"), (r"\bPMSM\b", "P M S M"), (r"\bERM\b", "E R M"),
    (r"\bLRA\b", "L R A"), (r"\bPWM\b", "P W M"), (r"\bADC\b", "A D C"), (r"\bDAC\b", "D A C"), (r"\bSPI\b", "S P I"),
    (r"\bI²C\b|\bI2C\b", "I squared C"), (r"\bUART\b", "you art"), (r"\bCAN\b", "can"), (r"\bGPIO\b", "G P I O"),
    (r"\bMCUs?\b", lambda m: "M C U" + ("s" if m.group(0).endswith("s") else "")), (r"\bFPGAs?\b",
    lambda m: "F P G A" + ("s" if m.group(0).endswith("s") else "")), (r"\bHDL\b", "H D L"), (r"\bRK4\b", "R K 4"),
    (r"\bELF\b", "elf"), (r"\bGDB\b", "G D B"), (r"\bLED(s?)\b", r"L E D\1"), (r"\bLVGL\b", "L V G L"),
    (r"\bCHSM\b", "C H S M"), (r"\bCSV\b", "C S V"), (r"\bSTM32\b", "S T M 32"), (r"\bRC\b", "R C"),
    (r"\bkHz\b", "kilohertz"), (r"\bHz\b", "hertz"), (r"\bN·m\b", "newton metres"), (r"\brpm\b", "R P M"),
    (r"\b3-D\b", "3 D"), (r"\b2-D\b", "2 D"), (r"→", " to "), (r"·", ","), (r"\be\.g\.", "for example"),
    (r"\bi\.e\.", "that is"), (r"`", ""), (r"\*\*?", ""),
]


def respell(text: str) -> str:
    for pattern, repl in SPOKEN:
        text = re.sub(pattern, repl, text)
    return text


def browser(width: int = 1700, height: int = 1000):
    from selenium import webdriver
    from selenium.webdriver.firefox.service import Service
    options = webdriver.FirefoxOptions()
    options.add_argument("-headless")
    path = os.environ.get("GECKODRIVER") or shutil.which("geckodriver")
    driver = webdriver.Firefox(options=options, service=Service(executable_path=path) if path else Service())
    driver.set_window_size(width, height)
    return driver


def pictures(folder: Path, out: Path, driver) -> list[Path]:
    """One 1600×900 PNG per slide, from the deck's print layout."""
    from selenium.webdriver.common.by import By
    page = slides.build(folder)
    driver.get(page.as_uri() + "?print")
    time.sleep(1.0)
    files = []
    for i, section in enumerate(driver.find_elements(By.CSS_SELECTOR, ".slide")):
        driver.execute_script("arguments[0].scrollIntoView()", section)
        file = out / f"slide-{i + 1:02d}.png"
        file.write_bytes(section.screenshot_as_png)
        files.append(file)
    return files


def print_pdf(folder: Path, driver) -> Path:
    """slides.pdf with real text: Firefox prints the deck at 1600×900 px a page."""
    import base64
    from selenium.webdriver.common.print_page_options import PrintOptions
    page = slides.build(folder)
    driver.get(page.as_uri() + "?print")
    time.sleep(1.0)
    options = PrintOptions()
    options.page_width, options.page_height = 1600 / 96 * 2.54, 900 / 96 * 2.54
    options.margin_top = options.margin_bottom = options.margin_left = options.margin_right = 0
    options.background = True
    options.shrink_to_fit = False
    out = folder / "slides.pdf"
    out.write_bytes(base64.b64decode(driver.print_page(options)))
    return out


def _wav_seconds(path: Path) -> float:
    with wave.open(str(path)) as w:
        return w.getnframes() / w.getframerate()


def _join_wavs(parts: list[tuple[Path | None, float]], out: Path, rate: int = 22050) -> None:
    """The narration as one WAV: each clip, then silence up to its slide's length."""
    with wave.open(str(out), "wb") as dst:
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        for clip, seconds in parts:
            written = 0
            if clip:
                with wave.open(str(clip)) as src:
                    if src.getframerate() != rate or src.getnchannels() != 1 or src.getsampwidth() != 2:
                        raise RuntimeError(f"{clip}: expected {rate} Hz mono 16-bit")
                    frames = src.readframes(src.getnframes())
                    dst.writeframes(frames)
                    written = len(frames) // 2
            dst.writeframes(b"\0\0" * max(0, int(round(seconds * rate)) - written))


def _stamp(t: float) -> str:
    h, rest = divmod(t, 3600)
    m, s = divmod(rest, 60)
    return f"{int(h):02d}:{int(m):02d}:{s:06.3f}"


def _cues(text: str, start: float, spoken: float) -> list[tuple[float, float, str]]:
    """Subtitle cues: the note split into sentences, timed by their length."""
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    total = sum(len(s) for s in sentences) or 1
    cues, t = [], start
    for s in sentences:
        d = spoken * len(s) / total
        cues.append((t, t + d, s))
        t += d
    return cues


def make(folder: Path, work: Path, size: str = "1280x720", crf: int = 30, pdf: bool = False,
         pause: float = 0.9, empty: float = 3.5) -> Path:
    deck = slides.parse(folder / "slides.md")
    number = int(deck["meta"].get("lecture", 0))
    notes = slides.narration(folder)
    (work / "frames").mkdir(parents=True, exist_ok=True)
    (work / "voice").mkdir(parents=True, exist_ok=True)
    driver = browser()
    try:
        frames = pictures(folder, work / "frames", driver)
        if pdf:
            print(print_pdf(folder, driver))
    finally:
        driver.quit()
    if len(frames) != len(notes):
        raise RuntimeError(f"{len(frames)} slides drawn, {len(notes)} notes")
    voice = Voice()
    parts, cues, chapters, t = [], [], [], 0.0
    titles = [deck["meta"].get("title", "")] + [
        next((re.sub(r"^#+\s*", "", line) for line in s["md"].splitlines() if line.startswith("#")), f"Slide {i + 2}")
        for i, s in enumerate(deck["slides"])]
    for i, (frame, text) in enumerate(zip(frames, notes)):
        clip, spoken = None, 0.0
        if text:
            clip = work / "voice" / f"note-{i + 1:02d}.wav"
            voice.speak(respell(text), clip)
            spoken = _wav_seconds(clip)
        seconds = spoken + pause if text else empty
        parts.append((clip, seconds))
        cues += _cues(text, t, spoken) if text else []
        chapters.append((t, t + seconds, titles[i]))
        t += seconds
    narration = work / "narration.wav"
    _join_wavs(parts, narration)
    listing = work / "frames.txt"
    lines = []
    for frame, (_, seconds) in zip(frames, parts):
        lines += [f"file '{frame.as_posix()}'", f"duration {seconds:.3f}"]
    lines.append(f"file '{frames[-1].as_posix()}'")              # the concat demuxer drops the last duration
    listing.write_text("\n".join(lines) + "\n")
    meta = work / "chapters.txt"
    meta.write_text(";FFMETADATA1\n" + "".join(
        f"[CHAPTER]\nTIMEBASE=1/1000\nSTART={int(a * 1000)}\nEND={int(b * 1000)}\ntitle={name}\n" for a, b, name in chapters))
    out_dir = folder / "video"
    out_dir.mkdir(exist_ok=True)
    vtt = out_dir / f"lecture-{number:02d}.vtt"
    vtt.write_text("WEBVTT\n\n" + "\n".join(f"{_stamp(a)} --> {_stamp(b)}\n{s}\n" for a, b, s in cues), encoding="utf-8")
    mp4 = out_dir / f"lecture-{number:02d}.mp4"
    w, h = size.split("x")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-i", str(narration), "-i", str(vtt), "-i", str(meta), "-map", "0:v", "-map", "1:a", "-map", "2:s",
                    "-map_metadata", "3", "-vf", f"scale={w}:{h}:flags=lanczos,fps=10,format=yuv420p",
                    "-c:v", "libx264", "-preset", "slow", "-tune", "stillimage", "-crf", str(crf),
                    "-c:a", "aac", "-b:a", "64k", "-ac", "1", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
                    "-movflags", "+faststart", "-shortest", str(mp4)], check=True)
    return mp4


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("folders", nargs="+", type=Path)
    ap.add_argument("--work", type=Path, help="frames and narration (default: a temporary folder)")
    ap.add_argument("--size", default="1280x720")
    ap.add_argument("--crf", type=int, default=30)
    ap.add_argument("--pdf", action="store_true", help="also slides.pdf")
    args = ap.parse_args(argv)
    for folder in args.folders:
        folder = folder.resolve()
        if args.work:
            out = make(folder, args.work / folder.name, args.size, args.crf, args.pdf)
        else:
            with tempfile.TemporaryDirectory(dir=os.environ.get("TMPDIR")) as tmp:
                out = make(folder, Path(tmp), args.size, args.crf, args.pdf)
        print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
