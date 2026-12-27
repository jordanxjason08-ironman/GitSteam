"""Release tools must refuse unsafe invocation before making an HTTP request."""
import contextlib
import io
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


DEPLOY = Path(__file__).resolve().parents[1] / "deploy"


class ReleaseCheckTests(unittest.TestCase):
    def test_old_or_malformed_credentials_rejected_before_network(self):
        origin = "https://owner.example"
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "owner.json"
            for fields in ({"username":"owner"}, {"session":None}, {"session":"a"*43+"; other=value"}):
                config.write_text(json.dumps(dict(fields, url=origin)))
                config.chmod(0o600)
                with self.subTest(fields=fields), patch("urllib.request.build_opener") as client:
                    check = runpy.run_path(str(DEPLOY / "check-public.py"))["main"]
                    args = ["check-public.py", "--url", origin, "--credentials-file", str(config)]
                    with patch.object(sys, "argv", args), contextlib.redirect_stderr(io.StringIO()) as stderr:
                        with self.assertRaises(SystemExit):
                            check()
                    self.assertIn("require a current owner session", stderr.getvalue())
                    client.return_value.open.assert_not_called()

    def test_optimized_python_cannot_silently_skip_checks(self):
        for name in ("check-public.py", "check-region.py"):
            with self.subTest(name=name):
                result = subprocess.run([sys.executable, "-I", "-O", "-B", str(DEPLOY / name), "--help"],
                                        text=True, capture_output=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("without -O or PYTHONOPTIMIZE", result.stderr)

    def test_private_config_cannot_be_used_for_another_origin(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "owner.json"
            config.write_text(json.dumps({"url": "https://owner.example"}))
            config.chmod(0o600)
            for target, reason in [
                ("http://owner.example", "Use an HTTPS origin"),
                ("https://owner.example/path", "Use an HTTPS origin"),
                ("https://other.example", "Credentials belong to another origin"),
                ("https://owner.example:444", "Credentials belong to another origin"),
            ]:
                with self.subTest(target=target), patch("urllib.request.build_opener") as client:
                    check = runpy.run_path(str(DEPLOY / "check-public.py"))["main"]
                    args = ["check-public.py", "--url", target, "--credentials-file", str(config)]
                    with patch.object(sys, "argv", args), contextlib.redirect_stderr(io.StringIO()) as stderr:
                        with self.assertRaises(SystemExit) as stopped:
                            check()
                    self.assertEqual(stopped.exception.code, 2)
                    self.assertIn(reason, stderr.getvalue())
                    client.return_value.open.assert_not_called()
