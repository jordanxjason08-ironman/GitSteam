"""Render GitSteam walkthroughs from timestamped, unmodified browser captures.

Capture folders contain frames.json: [{"file": "00000.jpg", "t": 0.0}, ...].
Only local captures are accepted. No website, account or media is downloaded.
Requires Python 3.9+ and FFmpeg with libx264, drawtext and palette filters.
"""
import argparse
import json
import shutil
import subprocess
import tempfile
from pathlib import Path


FILMS = {
    "discover": ("DISCOVER", False, [
        ("18-home-ready", 0, 4, "Browse the featured demos"),
        ("02-feature", 0, 6, "Switch to another featured project"),
        ("03-latest", 1, 4, "Find the newest repositories"),
        ("04-charts", 1, 4, "Compare the project charts"),
        ("06-topics", 1, 4, "Choose a creative topic"),
        ("08-topic", 1.6, 5, "Explore projects with a shared idea"),
    ]),
    "watch-download": ("WATCH & TRY", False, [
        ("09-search", .3, 5, "Search by name, idea or a similar spelling"),
        ("10-project", .6, 6, "Open the project and read the guide"),
        ("11-watch", 0, 8, "Watch the original demo - KuroCat by qianyiai"),
        ("16-media", .4, 6, "Filter the official images, videos and audio"),
        ("12-download", 0, 6, "Choose an official release for your OS"),
    ]),
    "save-revisit": ("SAVE & REVISIT", False, [
        ("13-save", 0, 5, "Save a guest Star in this browser only"),
        ("14-stars", 0, 4, "Return to your project wishlist"),
        ("15-recent", 0, 4, "Revisit recently opened projects"),
    ]),
    "mobile": ("MOBILE / CHINESE", True, [
        ("20-mobile-home", 0, 4, "Browse on a phone-sized screen"),
        ("21-mobile-charts", .5, 4, "Use the bottom navigation"),
        ("22-mobile-topics", .5, 4, "Explore creative topics"),
        ("23-mobile-topic", .5, 4, "Compare related projects"),
        ("25-mobile-project-ready", .5, 5, "Open a project"),
        ("26-mobile-watch", 0, 4, "Read the practical guide"),
        ("27-mobile-download", .5, 4, "View the official downloads"),
    ]),
    "self-hosted-admin": ("SELF-HOSTED / LOCAL DEMO", False, [
        ("28-admin-dashboard", 0, 4, "Fresh local data - no production analytics"),
        ("29-admin-settings", 0, 5, "Save the schedule, score and batch settings"),
        ("30-admin-features", 0, 6, "Pin a project to the homepage"),
        ("31-admin-review", 0, 4, "Review the candidate queue - currently empty"),
    ]),
}


def run(*args):
    subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *map(str, args)], check=True)


def quote(path):
    return "'" + str(path).replace("'", "'\\''") + "'"


def concat_frames(source, start, end, target):
    frames = json.loads((source / "frames.json").read_text())
    selected = [(idx, f) for idx, f in enumerate(frames) if start <= f["t"] < end]
    if not selected:
        raise ValueError("No captured frames in " + str(source))
    lines = []
    duration = 0
    for idx, frame in selected:
        path = (source / frame["file"]).resolve()
        if path.parent != source.resolve() or not path.is_file():
            raise ValueError("Invalid capture path")
        finish = min(end, frames[idx + 1]["t"] if idx + 1 < len(frames) else end)
        seconds = finish - frame["t"]
        if seconds <= 0:
            raise ValueError("Capture timestamps must increase")
        lines.extend(["file " + quote(path), f"duration {seconds:.6f}"])
        duration += seconds
    lines.append("file " + quote((source / selected[-1][1]["file"]).resolve()))
    target.write_text("\n".join(lines) + "\n")
    return duration


def draw_text(font, textfile, x, y, size, color):
    return f"drawtext=fontfile='{font}':textfile='{textfile}':x={x}:y={y}:fontsize={size}:fontcolor={color}"


def render(captures, output, font):
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="gitsteam-demo-") as temporary:
        tmp = Path(temporary)
        brand, site = tmp / "brand.txt", tmp / "site.txt"
        brand.write_text("GITSTEAM")
        site.write_text("gitsteam.51winwin.com")
        for name, (heading, mobile, takes) in FILMS.items():
            clips = []
            for number, (folder, start, end, caption) in enumerate(takes):
                frames = tmp / f"{name}-{number}.txt"
                duration = concat_frames(captures / folder, start, end, frames)
                label, text = tmp / "heading.txt", tmp / "caption.txt"
                label.write_text(heading)
                text.write_text(caption)
                if mobile:
                    filters = ["fps=24", "scale=500:1082:flags=lanczos", "pad=720:1280:110:99:color=0x0c0d11", "setsar=1",
                               draw_text(font, brand, 30, 24, 23, "0xffbb64"),
                               draw_text(font, label, 30, 58, 16, "0xb7b9c4"),
                               draw_text(font, text, 30, 1202, 20, "0xf9f9fb"),
                               draw_text(font, site, 30, 1240, 15, "0xb7b9c4")]
                else:
                    filters = ["fps=24", "pad=1600:1000:80:50:color=0x0c0d11", "setsar=1",
                               draw_text(font, brand, 80, 15, 22, "0xffbb64"),
                               draw_text(font, label, 260, 18, 17, "0xb7b9c4"),
                               draw_text(font, text, 80, 969, 20, "0xf9f9fb"),
                               draw_text(font, site, "w-tw-80", 971, 16, "0xb7b9c4")]
                clip = tmp / f"{name}-{number}.mp4"
                run("-f", "concat", "-safe", "0", "-i", frames, "-t", f"{duration:.6f}",
                    "-vf", ",".join(filters), "-an", "-map_metadata", "-1", "-c:v", "libx264",
                    "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-threads", "2", clip)
                clips.append(clip)
            playlist = tmp / "clips.txt"
            playlist.write_text("\n".join("file " + quote(p) for p in clips) + "\n")
            run("-f", "concat", "-safe", "0", "-i", playlist, "-c", "copy", "-map_metadata", "-1",
                "-movflags", "+faststart", output / (name + ".mp4"))
            run("-ss", "2", "-i", output / (name + ".mp4"), "-frames:v", "1", "-q:v", "2",
                output / (name + "-poster.jpg"))
            print("Rendered", name, flush=True)
        overview = [
            ("18-home-ready", 1, 3, "discover"),
            ("04-charts", 1, 3, "discover"),
            ("11-watch", 1, 3.5, "watch-download"),
            ("14-stars", 1, 3.5, "save-revisit"),
        ]
        files = []
        for number, (folder, start, end, _) in enumerate(overview):
            listing = tmp / f"overview-{number}.txt"
            duration = concat_frames(captures / folder, start, end, listing)
            part = tmp / f"overview-{number}.mp4"
            run("-f", "concat", "-safe", "0", "-i", listing, "-t", duration,
                "-vf", "fps=8,scale=960:600,setsar=1", "-an", "-c:v", "libx264", "-crf", "20",
                "-pix_fmt", "yuv420p", "-threads", "2", part)
            files.append(part)
        listing = tmp / "overview.txt"
        listing.write_text("\n".join("file " + quote(p) for p in files) + "\n")
        run("-f", "concat", "-safe", "0", "-i", listing,
            "-filter_complex", "fps=6,split[a][b];[a]palettegen=max_colors=160:stats_mode=diff[p];[b][p]paletteuse=dither=bayer:bayer_scale=4",
            "-loop", "0", output / "overview.gif")
    print("Rendered overview.gif", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("docs/media"))
    parser.add_argument("--font", type=Path, required=True, help="Local TrueType font with Latin glyphs")
    args = parser.parse_args()
    if not shutil.which("ffmpeg") or not args.font.is_file():
        parser.error("FFmpeg and an existing --font file are required")
    # FFmpeg filter text escaping is deliberately limited to ordinary local paths.
    if any(char in str(args.font.resolve()) for char in "'\\:;[]"):
        parser.error("Use a font path without filter-expression punctuation")
    render(args.capture_dir.resolve(), args.output_dir.resolve(), args.font.resolve())


if __name__ == "__main__":
    main()
