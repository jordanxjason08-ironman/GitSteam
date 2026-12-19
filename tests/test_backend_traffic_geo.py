import ipaddress
import struct
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from backend.traffic_geo import RegionLookup


def make_xdb(start, records):
    """Build a single /16 bucket with two addresses per segment."""
    address = ipaddress.ip_address(start)
    ipv4 = address.version == 4
    layout = struct.Struct("<IIHI" if ipv4 else "<16s16sHI")
    data = bytearray(256 + 65536 * 8)
    index = bytearray()
    for record in records:
        lo, hi = address, address + 1
        bounds = (int(lo), int(hi)) if ipv4 else (lo.packed, hi.packed)
        index.extend(layout.pack(*bounds, len(record), len(data)))
        data.extend(record)
        address += 2
    first, end = len(data), len(data) + len(index)
    struct.pack_into("<HHIIIHH", data, 0, 3, 1, 0, first, end - layout.size, address.version, 4)
    bucket = int.from_bytes(address.packed[:2], "big")
    struct.pack_into("<II", data, 256 + bucket * 8, first, end)
    return data + index


class RegionLookupTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.lookup = RegionLookup(root).lookup
        self.v4 = root / "ip2region_v4.xdb"
        self.v6 = root / "ip2region_v6.xdb"

    def test_ranges_placeholders_and_mapped_addresses(self):
        self.v4.write_bytes(make_xdb("8.8.8.8", [
            "中国|广东省|广州市|运营商|CN".encode(),
            b"Singapore|Singapore|0|provider|SG",
            b"United States|0|Detroit|provider|US",
            b"Reserved|Reserved|Reserved|0|0",
        ]))
        places = RegionLookup(self.v4.parent).places
        self.assertEqual(places("8.8.8.8"), ("中国", "广东省", "广州市"))
        self.assertEqual(places("8.8.8.10"), ("Singapore", "Singapore", ""))
        self.assertEqual(places("8.8.8.13"), ("United States", "", "Detroit"))
        self.assertEqual(places("8.8.8.15"), ("", "", ""))
        self.assertEqual(self.lookup("8.8.8.7"), "")
        self.assertEqual(self.lookup("8.8.8.8"), "中国 · 广东省 · 广州市")
        self.assertEqual(self.lookup("::ffff:8.8.8.9"), "中国 · 广东省 · 广州市")
        self.assertEqual(self.lookup("8.8.8.10"), "Singapore")
        self.assertEqual(self.lookup("8.8.8.13"), "United States · Detroit")
        self.assertEqual(self.lookup("8.8.8.14"), "")
        self.assertEqual(self.lookup("8.8.8.16"), "")
        self.assertEqual(self.lookup("8.9.8.8"), "")

    def test_registration_city_keeps_municipalities_but_never_guesses_from_a_province(self):
        self.v4.write_bytes(make_xdb("8.8.8.8", [
            b"South Korea|Seoul|0|provider|KR", b"Japan|Tokyo|Tokyo|provider|JP",
            b"United States|California|0|provider|US"]))
        pair = RegionLookup(self.v4.parent).country_city
        self.assertEqual(pair("8.8.8.8"), ("South Korea", "Seoul"))
        self.assertEqual(pair("8.8.8.10"), ("Japan", "Tokyo"))
        self.assertEqual(pair("8.8.8.12"), ("United States", ""))
        self.assertEqual(pair("::1"), ("", ""))

    def test_concurrent_ipv6_and_ipv4_lookups(self):
        self.v4.write_bytes(make_xdb("8.8.8.8", [b"Australia|0|0|provider|AU"]))
        self.v6.write_bytes(make_xdb("2606:4700::ff", [
            b"France|0|0|provider|FR", b"Canada|Ontario|Toronto|provider|CA"]))
        with ThreadPoolExecutor(max_workers=8) as pool:
            result = list(pool.map(self.lookup, ["2606:4700::100", "8.8.8.8", "2606:4700::101"] * 20))
        self.assertEqual(result, ["France", "Australia", "Canada · Ontario · Toronto"] * 20)

    def test_bad_or_nonpublic_addresses_skip_lookup(self):
        with patch.object(Path, "open", side_effect=AssertionError("unexpected file access")):
            for ip in (None, "", "oops", "8.8.8.8, 8.8.8.9", "127.0.0.1", "10.0.0.1", "100.64.0.1",
                       "192.0.2.1", "224.0.0.1", "::1", "::ffff:10.0.0.1", "2001:db8::1", "fe80::1%lo"):
                self.assertEqual(self.lookup(ip), "", ip)

    def test_missing_damaged_and_replaced_databases(self):
        self.assertEqual(self.lookup("8.8.8.8"), "")
        valid = make_xdb("8.8.8.8", [b"Japan|Tokyo|0|provider|JP"])
        for data in (b"", valid[:-1], make_xdb("2606:4700::1", [b"Japan|Tokyo|0|provider|JP"]),
                     make_xdb("8.8.8.8", [b"\xff"]), make_xdb("8.8.8.8", [b"unexpected|provider"])):
            self.v4.write_bytes(data)
            self.assertEqual(self.lookup("8.8.8.8"), "")
        self.v4.write_bytes(valid)
        self.assertEqual(self.lookup("8.8.8.8"), "Japan · Tokyo")
