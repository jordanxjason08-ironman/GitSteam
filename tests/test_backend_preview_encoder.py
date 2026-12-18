import base64
import shutil
import struct
import subprocess
import unittest
from unittest.mock import patch
import zlib

from backend import preview_encoder as encoder


# Synthetic 8×6 images. The animated GIF is red for 700 ms, then blue for 700 ms.
GIF = base64.b64decode(
    "R0lGODlhCAAGAIEAAP8AAAAAAAAAAAAAACH/C05FVFNDQVBFMi4wAwEAAAAh+QQARgAAACwAAAAACAAGAAAIDgABCBxIsKDB"
    "gwgTDgwIACH5BAFGAAEALAAAAAAIAAYAgQAA/wAAAAAAAAAAAAgOAAEIHEiwoMGDCBMODAgAOw==")
WEBP = base64.b64decode(
    "UklGRjwAAABXRUJQVlA4IDAAAADQAQCdASoIAAYAAUAmJaACdLoB+AADsAD+8ut//NgVzXPv9//S4P0uD9Lg/9KQAAA=")
JPEG = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsLDBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAx"
    "NDQ0Hyc5PTgyPC4zNDL/2wBDAQkJCQwLDBgNDRgyIRwhMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIyMjIy"
    "MjIyMjIyMjL/wAARCAAGAAgDASIAAhEBAxEB/8QAFQABAQAAAAAAAAAAAAAAAAAAAAb/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/8QA"
    "FQEBAQAAAAAAAAAAAAAAAAAABgf/xAAUEQEAAAAAAAAAAAAAAAAAAAAA/9oADAMBAAIRAxEAPwCLAGVxf//Z")


def png(width, height):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    pixels = (b"\0" + b"\x7f\x50\x20" * width) * height
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b"")


class PreviewEncoderTests(unittest.TestCase):
    @patch("backend.preview_encoder.subprocess.run")
    def test_unknown_or_oversized_data_never_reaches_decoder(self, run):
        for data in (b"", b"<svg><image href='https://example.org'/></svg>", b"#EXTM3U\n" + b"x" * 100,
                     GIF[:6] + struct.pack("<HH", 4096, 4096) + GIF[10:], b"GIF89a" + b"0" * encoder.MAX_INPUT,
                     b"RIFF" + b"\0" * 4 + b"WEBP" + b"\0" * 24, b"\xff\xd8\xff" + b"\0" * 100):
            with self.assertRaises(ValueError):
                encoder.encode_previews(data)
        run.assert_not_called()

    @patch("backend.preview_encoder.subprocess.run")
    def test_only_pipes_and_bound_decoding(self, run):
        run.side_effect = subprocess.TimeoutExpired("ffmpeg", 6)
        with self.assertRaisesRegex(ValueError, "timed out"):
            encoder.encode_previews(GIF)
        command = run.call_args.args[0]
        for option, expected in [("-protocol_whitelist", "pipe"), ("-i", "pipe:0"), ("-threads", "1"),
                                 ("-f", "gif"), ("-c:v", "gif"), ("-max_pixels", str(encoder.MAX_PIXELS))]:
            self.assertEqual(command[command.index(option) + 1], expected)
        self.assertEqual(command[-1], "pipe:1")
        self.assertEqual(set(run.call_args.kwargs["env"]), {"PATH"})
        self.assertLessEqual(run.call_args.kwargs["timeout"], 6)
        run.side_effect = None
        for body in (b"x" * (512 * 1024 + 1), GIF, b""):
            run.return_value = subprocess.CompletedProcess([], 0, body)
            with self.assertRaises(ValueError):
                encoder.encode_previews(png(8, 6))

    @patch("backend.preview_encoder.subprocess.run")
    def test_gif_rewind_failure_retries_first_frame_over_pipe(self, run):
        run.side_effect = [subprocess.CompletedProcess([], 1, b""), subprocess.CompletedProcess([], 0, WEBP)]
        self.assertEqual(encoder.encode_previews(GIF), (WEBP, WEBP))
        command = run.call_args.args[0]
        self.assertEqual(command[command.index("-f") + 1], "gif_pipe")
        self.assertEqual(command[command.index("-protocol_whitelist") + 1], "pipe")

    def test_animated_webp_requires_a_complete_first_canvas(self):
        size = b"\x07\0\0\x05\0\0"
        frame = bytes(6) + size + b"\xc8\0\0\0" + WEBP[12:]
        anim = (b"WEBPVP8X" + struct.pack("<I", 10) + b"\x02\0\0\0" + size +
                b"ANIM" + struct.pack("<I", 6) + bytes(6) + b"ANMF" + struct.pack("<I", len(frame)) + frame)
        animated = b"RIFF" + struct.pack("<I", len(anim)) + anim
        self.assertEqual(encoder._webp_still(animated), WEBP)
        with self.assertRaisesRegex(ValueError, "standalone first frame"):
            encoder._webp_still(animated[:52] + b"\x01" + animated[53:])

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional FFmpeg encoder is not installed")
    def test_real_static_images_no_upscaling_and_aspect_ratio(self):
        wide = png(1620, 810)
        main, small = encoder.encode_previews(wide)
        self.assertEqual(encoder._source(main), ("webp_pipe", "webp", 1080, 540))
        self.assertEqual(encoder._source(small), ("webp_pipe", "webp", 400, 200))
        for data, expected in ((JPEG, [(8, 6)] * 2), (png(800, 1600), [(400, 800), (150, 300)]),
                               (small, [(400, 200)] * 2)):
            with self.subTest(expected=expected):
                self.assertEqual([encoder._source(b)[2:] for b in encoder.encode_previews(data)], expected)

    @unittest.skipUnless(shutil.which("ffmpeg"), "Optional FFmpeg encoder is not installed")
    def test_real_gif_takes_one_second_frame_and_short_gif_falls_back(self):
        short = GIF[:GIF.index(b"\x21\xf9", GIF.index(b"\x21\xf9") + 1)] + b";"
        for data, expected_dominant in [(GIF, 2), (short, 0)]:
            main, thumb = encoder.encode_previews(data)
            self.assertEqual(main, thumb)
            self.assertEqual(encoder._source(main)[2:], (8, 6))
            pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-protocol_whitelist", "pipe",
                                              "-f", "webp_pipe", "-i", "pipe:0", "-f", "rawvideo",
                                              "-pix_fmt", "rgb24", "-threads", "1", "pipe:1"],
                                             input=main, timeout=4)
            self.assertGreater(pixels[expected_dominant], 200)
