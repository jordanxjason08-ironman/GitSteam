"""Read country, subdivision and city from local ip2region XDB files."""

import ipaddress
import struct
from pathlib import Path


_HEADER = struct.Struct("<HH4xIIHH")
_VECTOR = struct.Struct("<II")
_SEGMENTS = {4: struct.Struct("<IIHI"), 6: struct.Struct("<16s16sHI")}
_DATA_START = 256 + 65536 * _VECTOR.size


def _label(record):
    # The bundled five columns end with ISP and country code. Never retain those.
    fields = record.decode("utf-8").split("|")
    if len(fields) != 5:
        return ""
    places = (part.strip() for part in fields[:3])
    return " · ".join(dict.fromkeys(p for p in places if p not in ("", "0", "Reserved")))


def _search(file, address):
    version, policy, first, last, family, width = _HEADER.unpack(file.read(_HEADER.size))
    if (version, policy, family, width) != (3, 1, address.version, 4):
        return ""
    segment = _SEGMENTS[family]
    stride = segment.size
    if first < _DATA_START or first > last or (last - first) % stride:
        return ""

    # The first two address bytes select a small slice of the sorted range index.
    bucket = int.from_bytes(address.packed[:2], "big")
    file.seek(256 + bucket * _VECTOR.size)
    start, end = _VECTOR.unpack(file.read(_VECTOR.size))
    if not first <= start <= end <= last + stride or (start - first) % stride or (end - start) % stride:
        return ""
    # Upstream files can point one record past the final segment.
    low, high = 0, (min(end, last) - start) // stride
    key = int(address) if family == 4 else address.packed
    while low <= high:
        mid = (low + high) // 2
        file.seek(start + mid * stride)
        lower, upper, size, offset = segment.unpack(file.read(stride))
        if key < lower:
            high = mid - 1
        elif key > upper:
            low = mid + 1
        else:
            if not 0 < size <= 512 or offset < _DATA_START or offset + size > first:
                return ""
            file.seek(offset)
            record = file.read(size)
            return _label(record) if len(record) == size else ""
    return ""


class RegionLookup:
    def __init__(self, directory: Path):
        self.directory = Path(directory)

    def lookup(self, ip: str) -> str:
        if not isinstance(ip, str) or not ip or "%" in ip:
            return ""
        try:
            address = ipaddress.ip_address(ip)
            if address.version == 6 and address.ipv4_mapped:
                address = address.ipv4_mapped
            if not address.is_global or address.is_reserved or address.is_multicast:
                return ""
            # Each request owns its cursor. Closing it also allows live file replacement.
            path = self.directory / f"ip2region_v{address.version}.xdb"
            with path.open("rb") as file:
                return _search(file, address)
        except (OSError, ValueError, struct.error):
            return ""
