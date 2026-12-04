"""Docs media from a tutorial video: one still per chapter, a poster, WebVTT subtitles and a chapter list.

    python3 stills.py VIDEO.mp4 OUT_DIR [--width 1200] [--at 0.4]

Writes OUT_DIR/images/<stem>-NN.jpg (a frame `--at` of the way into chapter NN), OUT_DIR/images/<stem>-poster.jpg,
OUT_DIR/video/<stem>.vtt (from the .srt beside the video) and prints the chapters as Markdown (time, title, still),
ready for the docs page. Needs ffmpeg/ffprobe.
"""
import argparse, json, re, subprocess
from pathlib import Path


def chapters(video):
    raw = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_chapters", "-show_format", str(video)],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(raw)
    return [(float(c["start_time"]), float(c["end_time"]), c.get("tags", {}).get("title", "")) for c in data["chapters"]], \
        float(data["format"]["duration"])


def frame(video, at, out, width):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1",
                    "-vf", f"scale={width}:-2:flags=lanczos", "-q:v", "4", str(out)], check=True)


def vtt(srt, out):
    text = srt.read_text(encoding="utf-8")
    text = re.sub(r"(\d\d:\d\d:\d\d),(\d\d\d)", r"\1.\2", text)
    out.write_text("WEBVTT\n\n" + text, encoding="utf-8")


def stamp(seconds):
    m, s = divmod(int(seconds), 60)
    return f"{m}:{s:02d}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("out")
    ap.add_argument("--width", type=int, default=1200)
    ap.add_argument("--at", type=float, default=0.4, help="where in each chapter the still is taken (0..1)")
    a = ap.parse_args()
    video, out = Path(a.video), Path(a.out)
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "video").mkdir(parents=True, exist_ok=True)
    marks, length = chapters(video)
    rows = []
    for i, (start, end, title) in enumerate(marks):
        still = out / "images" / f"{video.stem}-{i:02d}.jpg"
        frame(video, start + (end - start) * a.at, still, a.width)
        rows.append((start, title, still.name))
    title_chapter = next((m for m in marks if m[2] not in ("Introduction", "Summary")), marks[0])
    frame(video, title_chapter[0] + 1.0, out / "images" / f"{video.stem}-poster.jpg", a.width)
    srt = video.with_suffix(".srt")
    if srt.is_file():
        vtt(srt, out / "video" / f"{video.stem}.vtt")
    print(f"<!-- {video.name}: {stamp(length)} -->")
    for start, title, name in rows:
        print(f"| [{stamp(start)}](#){{ data-seek=\"{start:.1f}\" }} | {title} | ![{title}](images/{name}) |")


if __name__ == "__main__":
    main()
