"""Make two static WebP previews in memory, without URL or file inputs."""
import os
import subprocess
import threading
import time


MAX_INPUT = 16 * 1024 * 1024
MAX_PIXELS = 8_400_000
MAIN = (1080, 800)
THUMB = (400, 300)
_worker = threading.Lock()


def _jpeg_size(data):
    # Only baseline, extended sequential or progressive 8-bit JPEGs.
    at = 2
    while at + 4 <= min(len(data), 512 * 1024) and data[at] == 0xff:
        if data[at + 1] == 0xff:
            at += 1
            continue
        marker = data[at + 1]
        length = int.from_bytes(data[at + 2:at + 4], "big")
        if marker in (0xda, 0xd9) or length < 2 or at + 2 + length > len(data):
            break
        if marker in (0xc0, 0xc1, 0xc2) and length >= 11 and data[at + 4] == 8:
            return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
        at += 2 + length
    raise ValueError("Invalid JPEG header")


def _webp_size(data):
    if int.from_bytes(data[4:8], "little") + 8 != len(data):
        raise ValueError("Incomplete WebP")
    tag = data[12:16]
    if tag == b"VP8 " and data[23:26] == b"\x9d\x01\x2a":
        return int.from_bytes(data[26:28], "little") & 0x3fff, int.from_bytes(data[28:30], "little") & 0x3fff
    if tag == b"VP8L" and data[20] == 0x2f:
        packed = int.from_bytes(data[21:25], "little")
        return (packed & 0x3fff) + 1, ((packed >> 14) & 0x3fff) + 1
    if tag == b"VP8X" and not data[20] & 0x02:
        return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    raise ValueError("Unsupported WebP header")


def _webp_still(data):
    # FFmpeg 6 cannot decode animation containers directly. Only unwrap a
    # complete first canvas, never a delta or a later frame of an animation.
    if not (isinstance(data, bytes) and 46 <= len(data) <= MAX_INPUT and data.startswith(b"RIFF")
            and data[8:16] == b"WEBPVP8X" and data[20] & 2):
        return data
    if int.from_bytes(data[4:8], "little") + 8 != len(data):
        raise ValueError("Incomplete WebP")
    at = 30
    while at + 8 <= len(data):
        size = int.from_bytes(data[at + 4:at + 8], "little")
        end = at + 8 + size
        if end > len(data):
            break
        if data[at:at + 4] == b"ANMF":
            if size < 26 or data[at + 8:at + 20] != bytes(6) + data[24:30]:
                break
            payload = data[at + 24:end]
            if payload[:4] not in (b"VP8 ", b"VP8L") or int.from_bytes(payload[4:8], "little") + 8 != len(payload):
                break
            return b"RIFF" + (len(payload) + 4).to_bytes(4, "little") + b"WEBP" + payload
        at = end + size % 2
    raise ValueError("WebP lacks a standalone first frame")


def _source(data):
    if not isinstance(data, bytes) or not 30 <= len(data) <= MAX_INPUT:
        raise ValueError("Invalid preview source size")
    if data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"):
        width, height = int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
        demuxer, codec = "png_pipe", "png"
    elif data.startswith((b"GIF87a", b"GIF89a")):
        width, height = int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
        demuxer = codec = "gif"
    elif data.startswith(b"\xff\xd8\xff"):
        width, height = _jpeg_size(data)
        demuxer, codec = "jpeg_pipe", "mjpeg"
    elif data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        width, height = _webp_size(data)
        demuxer, codec = "webp_pipe", "webp"
    else:
        raise ValueError("Unsupported preview source")
    if not (0 < width <= 8192 and 0 < height <= 8192 and width * height <= MAX_PIXELS):
        raise ValueError("Unsafe preview dimensions")
    return demuxer, codec, width, height


def _encode(data, bounds, deadline, seek=False):
    demuxer, codec, _, _ = _source(data)
    width, height = bounds
    limit = (512 if bounds == MAIN else 112) * 1024
    if codec == "gif" and not seek:
        demuxer = "gif_pipe"
    frame = "fps=1:start_time=1:round=up," if seek else ""
    # Force the demuxer and decoder. Never allow FFmpeg to probe a playlist,
    # open a filename or follow a URL embedded in the input.
    command = [
        "ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror",
        "-max_alloc", str(48 * 1024 * 1024), "-cpucount", "1", "-filter_threads", "1",
        "-threads", "1", "-max_pixels", str(MAX_PIXELS), "-protocol_whitelist", "pipe",
        "-f", demuxer, "-c:v", codec, "-i", "pipe:0",
        "-map", "0:v:0", "-map_metadata", "-1", "-an", "-sn", "-dn", "-frames:v", "1",
        "-vf", frame + f"scale=w='min(iw,{width})':h='min(ih,{height})':force_original_aspect_ratio=decrease,setsar=1",
        "-threads", "1", "-c:v", "libwebp", "-quality", "76" if bounds == MAIN else "72",
        "-fs", str(limit), "-f", "image2pipe", "pipe:1",
    ]
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise ValueError("Preview encoding timed out")
    try:
        # Do not pass service credentials or FFREPORT (which would write to disk).
        result = subprocess.run(command, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env={"PATH": os.environ.get("PATH", os.defpath)}, timeout=remaining, check=False)
    except subprocess.TimeoutExpired:
        raise ValueError("Preview encoding timed out") from None
    if seek and not result.stdout:
        # The GIF ended before 1 s or the demuxer could not rewind stdin.
        # The pipe-specific demuxer can still read the first frame.
        return _encode(data, bounds, deadline)
    if result.returncode or len(result.stdout) > limit:
        raise ValueError("Preview conversion failed")
    kind, _, w, h = _source(result.stdout)
    if kind != "webp_pipe" or w > width or h > height:
        raise ValueError("Invalid WebP preview")
    return result.stdout


def encode_previews(data: bytes) -> tuple[bytes, bytes]:
    """Return (cover, thumbnail), sharing a wall-clock budget across sequential jobs."""
    deadline = time.monotonic() + 6
    if not _worker.acquire(timeout=6):
        raise ValueError("Preview encoder is busy")
    try:
        data = _webp_still(data)
        main = _encode(data, MAIN, deadline, seek=isinstance(data, bytes) and data.startswith(b"GIF"))
        _, _, width, height = _source(main)
        if width <= THUMB[0] and height <= THUMB[1] and len(main) <= 112 * 1024:
            return main, main
        return main, _encode(main, THUMB, deadline)
    finally:
        _worker.release()
