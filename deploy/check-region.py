"""Test the release's Nginx language hints on a private temporary Unix socket.

Usage on a machine with Nginx and curl: python3 deploy/check-region.py /path/to/gitsteam-cn.geo
"""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

if not __debug__:
    sys.exit("Region checks require assertions. Run Python without -O or PYTHONOPTIMIZE.")

template = Path(__file__).with_name("gitsteam-https.conf").read_text()
geo = re.search(r"^geo \$gitsteam_lang \{[^}]*\}", template, re.M).group()
# Only the isolated fixture accepts test IPs. The actual site uses the direct peer.
geo = geo.replace("geo $gitsteam_lang", "geo $arg_ip $gitsteam_lang")
geo = geo.replace("/etc/nginx/snippets/gitsteam-cn.geo", "cn.geo")
filters = re.findall(r"^ +(sub_filter .*?;)$", template, re.M)
assert len(filters) == 3 and filters[1] == filters[2]
sample = """<html data-region="auto"><a href="#updates">"""
cases = {
    "114.114.114.114": "zh", "223.5.5.5": "zh", "119.29.29.29": "zh",
    "2400:3200::1": "zh", "2402:4e00::": "zh",
    "133.1.1.1": "ja", "210.89.160.88": "ko",
    "8.8.8.8": "en", "1.1.1.1": "en", "2001:4860:4860::8888": "en",
    "203.198.7.66": "en", "127.0.0.1": "auto", "::1": "auto", "192.168.1.2": "auto"
}
with tempfile.TemporaryDirectory(prefix="gs-geo-") as tmp:
    directory = Path(tmp)
    (directory / "cn.geo").write_bytes(Path(sys.argv[1]).read_bytes())
    socket = directory / "test.sock"
    config = f"""daemon off;
master_process off;
pid {directory}/nginx.pid;
error_log stderr error;
events {{}}
http {{
    access_log off;
    {geo}
    server {{
        listen unix:{socket};
        default_type text/html;
        {filters[0]}
        {filters[1]}
        sub_filter_once off;
        location / {{ return 200 '{sample}'; }}
    }}
}}
"""
    (directory / "nginx.conf").write_text(config)
    proc = subprocess.Popen(["nginx", "-p", tmp + "/", "-c", "nginx.conf"])
    try:
        for _ in range(100):
            if socket.exists() or proc.poll() is not None:
                break
            time.sleep(0.02)
        assert proc.poll() is None and socket.exists(), "Isolated Nginx failed to start"
        for address, expected in cases.items():
            html = subprocess.check_output(["curl", "-q", "--unix-socket", str(socket), "-fsS",
                "--max-time", "3", f"http://localhost/?ip={address}"], text=True)
            assert html == sample.replace("auto", expected).replace("#updates", "/manage#updates"), (address, html)
            print(address, expected)
    finally:
        proc.terminate()
        proc.wait(timeout=5)
