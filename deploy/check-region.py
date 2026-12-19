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
    "83.32.0.1": "es", "2a02:9000::1": "es",  # ES
    "186.128.0.1": "es", "2800:2000::1": "es",  # AR
    "179.58.0.1": "es", "2001:1378::1": "es",  # BO
    "191.112.0.1": "es", "2001:1310::1": "es",  # CL
    "181.128.0.1": "es", "2800:e0::1": "es",  # CO
    "201.192.0.1": "es", "2001:1330::1": "es",  # CR
    "152.206.0.1": "es", "2001:1340::1": "es",  # CU
    "152.166.0.1": "es", "2001:1308::1": "es",  # DO
    "186.68.0.1": "es", "2800:9a0::1": "es",  # EC
    "168.234.0.1": "es", "2001:1360::1": "es",  # GT
    "181.210.0.1": "es", "2800:6a0::1": "es",  # HN
    "189.128.0.1": "es", "2806:1000::1": "es",  # MX
    "186.76.0.1": "es", "2800:10::1": "es",  # NI
    "186.72.0.1": "es", "2800:350::1": "es",  # PA
    "190.232.0.1": "es", "2001:1388::1": "es",  # PE
    "66.50.0.1": "es", "2604:1400::1": "es",  # PR
    "181.120.0.1": "es", "2803:2a00::1": "es",  # PY
    "190.86.0.1": "es", "2800:880::1": "es",  # SV
    "167.56.0.1": "es", "2800:a0::1": "es",  # UY
    "186.88.0.1": "es", "2800:1000::1": "es",  # VE
    "200.160.2.3": "en", "193.136.2.1": "en",  # Brazil, Portugal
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
