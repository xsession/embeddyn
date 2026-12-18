"""Assemble a recording (timeline.json from tutorial.py) into an MP4: frames with their durations, the narration
clips placed at their start times, captions as subtitles (also written as .srt and .vtt) and chapters.

    python3 assemble.py TAKE_DIR OUT.mp4 [--fps 30] [--crf 22] [--title TITLE] [--size 1280x720]
"""
import argparse, array, json, re, subprocess, wave
from pathlib import Path


def stamp(seconds, sep=","):
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def plain(html):
    text = re.sub(r"<[^>]+>", "", html)
    return text.replace("&gt;", ">").replace("&lt;", "<").replace("&amp;", "&").strip()


def narration(clips, length, path):
    """One mono WAV of `length` seconds with every clip mixed in at its start."""
    rate = None
    for _, wav, _ in clips:
        if wav:
            with wave.open(wav) as w:
                rate = w.getframerate()
            break
    rate = rate or 22050
    total = array.array("h", bytes(2 * (int(length * rate) + rate)))
    ends = []
    for start, wav, _ in clips:
        if not wav:
            ends.append(start)
            continue
        with wave.open(wav) as w:
            assert w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == rate, wav
            samples = array.array("h", w.readframes(w.getnframes()))
        at = int(start * rate)
        for i, v in enumerate(samples):
            if at + i < len(total):
                total[at + i] = max(-32768, min(32767, total[at + i] + v))
        ends.append(start + len(samples) / rate)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(total.tobytes())
    return ends


def subtitles(clips, ends, length, path):
    lines = []
    for i, ((start, _, caption), end) in enumerate(zip(clips, ends)):
        following = clips[i + 1][0] if i + 1 < len(clips) else length
        stop = min(following, max(end + 0.8, start + 1.5))
        lines.append(f"{i + 1}\n{stamp(start)} --> {stamp(stop)}\n{plain(caption)}\n")
    path.write_text("\n".join(lines), encoding="utf-8")


def chapters(marks, length, path, title, intro="Introduction", outro="Summary"):
    marks = [list(m) for m in marks]
    if not marks or marks[0][0] > 0.5:
        marks.insert(0, [0.0, intro])
    out = [";FFMETADATA1", f"title={title}"]
    for i, (start, title) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else length
        if end - start < 0.5:
            continue
        title = title or (intro if i == 0 else outro)
        out += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(start * 1000)}", f"END={int(end * 1000)}", f"title={title}"]
    path.write_text("\n".join(out) + "\n", encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("take")
    ap.add_argument("out")
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--crf", type=int, default=22)
    ap.add_argument("--title", default="embeddyn Lab: firmware to a working motor drive")
    ap.add_argument("--size", help="WIDTHxHEIGHT of the video (default: the recording's)")
    a = ap.parse_args()
    take, out = Path(a.take), Path(a.out)
    tl = json.loads((take / "timeline.json").read_text())
    frames = [(p, d) for p, d in tl["frames"] if d > 0]
    length = sum(d for _, d in frames)
    listing = take / "frames.txt"
    with listing.open("w") as f:
        for p, d in frames:
            f.write(f"file '{p}'\nduration {d:.4f}\n")
        f.write(f"file '{frames[-1][0]}'\n")          # the concat demuxer uses the last entry's duration only if repeated
    wav, srt, meta = take / "narration.wav", out.with_suffix(".srt"), take / "chapters.txt"
    ends = narration(tl["clips"], length, wav)
    subtitles(tl["clips"], ends, length, srt)
    chapters(tl["chapters"], length, meta, a.title)
    w, h = tl["size"] if not a.size else map(int, a.size.lower().split("x"))
    vtt = out.with_suffix(".vtt")
    vtt.write_text("WEBVTT\n\n" + re.sub(r"(\d\d:\d\d:\d\d),(\d\d\d)", r"\1.\2", srt.read_text(encoding="utf-8")),
                   encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "warning",
                    "-f", "concat", "-safe", "0", "-i", str(listing), "-i", str(wav), "-i", str(meta), "-i", str(srt),
                    "-map", "0:v", "-map", "1:a", "-map", "3:s", "-map_metadata", "2", "-map_chapters", "2",
                    "-vf", f"fps={a.fps},scale={w}:{h}:flags=lanczos,format=yuv420p",
                    "-c:v", "libx264", "-preset", "medium", "-crf", str(a.crf), "-tune", "stillimage",
                    "-c:a", "aac", "-b:a", "96k", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
                    "-shortest", "-movflags", "+faststart", str(out)], check=True)
    print(f"{out}: {length:.1f} s, {len(frames)} frames, {len(tl['clips'])} narration clips, "
          f"{out.stat().st_size / 1e6:.1f} MB; subtitles {srt}, {vtt}")


if __name__ == "__main__":
    main()
