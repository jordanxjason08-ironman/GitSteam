"""Bounded HTTP with public-address checks on every hop and pinned DNS results."""
import http.client
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlencode, urljoin, urlsplit

from .errors import DiscoveryError


@dataclass
class Response:
    status: int
    headers: dict
    body: bytes
    url: str

    def text(self):
        return self.body.decode("utf-8", errors="replace")


FAKE_IP_NETWORK = ipaddress.ip_network("198.18.0.0/15")
IPV4_TRANSLATED = ipaddress.ip_network("::ffff:0:0:0/96")
NAT64_WELL_KNOWN = ipaddress.ip_network("64:ff9b::/96")
NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
IPV4_COMPATIBLE = ipaddress.ip_network("::/96")
# Bootstrap addresses are fixed public resolver addresses, never system DNS.
# Contracts checked 2026-12-11:
# https://developers.cloudflare.com/1.1.1.1/encryption/dns-over-https/make-api-requests/dns-json/
# https://developers.google.com/speed/public-dns/docs/doh/json
DOH_PROVIDERS = (("cloudflare-dns.com", "1.1.1.1", "/dns-query"),
                 ("dns.google", "8.8.8.8", "/resolve"))
DOH_TIMEOUT = 3
DOH_MAX_BYTES = 32768


def _embedded_ipv4(address):
    if isinstance(address, ipaddress.IPv4Address):
        return [address]
    if address.ipv4_mapped:
        return [address.ipv4_mapped]
    if address in IPV4_TRANSLATED or address in NAT64_WELL_KNOWN or address in IPV4_COMPATIBLE:
        return [ipaddress.IPv4Address(int(address) & 0xffffffff)]
    if address.sixtofour:
        return [address.sixtofour]
    if address.teredo:
        return list(address.teredo)
    return []


def is_public_address(value):
    """Also check embedded IPv4: Python 3.9 misclassifies translated IPv6."""
    try:
        if not isinstance(value, str) or "%" in value:
            return False
        address = ipaddress.ip_address(value)
        if not address.is_global or address.is_multicast:
            return False
        if isinstance(address, ipaddress.IPv6Address) and address in NAT64_LOCAL:
            return False
        return all(item.is_global and not item.is_multicast for item in _embedded_ipv4(address))
    except ValueError:
        return False


def _is_fake_address(value):
    try:
        return any(item in FAKE_IP_NETWORK for item in _embedded_ipv4(ipaddress.ip_address(value)))
    except (ValueError, TypeError):
        return False


def public_hostname(host):
    if not host or host.lower().rstrip(".") in ("localhost", "localhost.localdomain"):
        return False
    host = host.lower().rstrip(".")
    if host.endswith((".localhost", ".local", ".internal", ".home", ".lan")):
        return False
    try:
        ipaddress.ip_address(host)
        return is_public_address(host)
    except ValueError:
        try:
            ascii_host = host.encode("idna").decode("ascii")
        except UnicodeError:
            return False
        labels = ascii_host.split(".")
        return (len(ascii_host) <= 253 and len(labels) >= 2 and not labels[-1].isdigit()
                and all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels))


def _resolve(host):
    return list(dict.fromkeys(entry[4][0] for entry in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)))


def query_public_dns(host, provider):
    """A-record lookup via authenticated DoH, with no redirects or credentials."""
    if provider not in DOH_PROVIDERS or not public_hostname(host):
        raise ValueError("Invalid public DNS request")
    dns_host, bootstrap_ip, endpoint = provider
    context = ssl.create_default_context()
    conn = http.client.HTTPSConnection(dns_host, 443, timeout=DOH_TIMEOUT, context=context)
    conn._create_connection = lambda address, timeout=None, source_address=None: socket.create_connection(
        (bootstrap_ip, 443), timeout, source_address)
    try:
        conn.request("GET", endpoint + "?" + urlencode({"name": host, "type": "A", "cd": "false"}),
                     headers={"Accept": "application/dns-json", "Accept-Encoding": "identity", "User-Agent": "CreativeAtlasLocal/1.0"})
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError("Public DNS unavailable")
        length = response.getheader("content-length", "")
        content_type = response.getheader("content-type", "").split(";", 1)[0].lower()
        if content_type not in ("application/json", "application/dns-json") or (length.isdigit() and int(length) > DOH_MAX_BYTES):
            raise ValueError("Invalid public DNS response")
        body = response.read(DOH_MAX_BYTES + 1)
        if len(body) > DOH_MAX_BYTES:
            raise ValueError("Public DNS response too large")
        payload = json.loads(body)
        if not isinstance(payload, dict) or payload.get("Status") != 0 or payload.get("TC") is True:
            raise ValueError("Public DNS did not resolve this name")
        questions = payload.get("Question")
        if (not isinstance(questions, list) or len(questions) != 1 or not isinstance(questions[0], dict)
                or questions[0].get("name", "").lower().rstrip(".") != host.lower().rstrip(".")
                or questions[0].get("type") != 1):
            raise ValueError("Public DNS question mismatch")
        answers = payload.get("Answer")
        if not isinstance(answers, list) or len(answers) > 128:
            raise ValueError("Invalid public DNS answers")
        addresses, ttls = [], []
        for answer in answers:
            if not isinstance(answer, dict):
                raise ValueError("Invalid public DNS record")
            ttl = answer.get("TTL", 0)
            if type(ttl) is not int or not 0 <= ttl <= 0x7fffffff:
                raise ValueError("Invalid DNS cache lifetime")
            ttls.append(ttl)
            if answer.get("type") == 1:
                value = answer.get("data")
                if not is_public_address(value) or not isinstance(ipaddress.ip_address(value), ipaddress.IPv4Address):
                    raise ValueError("Public DNS returned a nonpublic address")
                if value not in addresses:
                    addresses.append(value)
        if not addresses:
            raise ValueError("Public DNS returned no public A record")
        return {"addresses": addresses, "ttl": min(300, min(ttls))}
    finally:
        conn.close()


class PublicDNSResolver:
    """Recover only proxy benchmark DNS; never override a real private answer."""
    def __init__(self, system_resolver=None, doh_lookup=None, clock=None):
        self.system_resolver = system_resolver or _resolve
        self.doh_lookup = doh_lookup or query_public_dns
        self.clock = clock or time.monotonic
        self.cache = {}
        self.lookup_times = []
        self.lock = threading.RLock()

    @staticmethod
    def _failure():
        return DiscoveryError("proxy_dns_unavailable", "本机代理 DNS 返回了 Fake-IP，但安全的公共 DNS 解析尚未完成。",
                              "请检查代理的 DNS/DoH 与公网连接后重试；为保护本机，未连接 Fake-IP 或内网地址。", status=502)

    def __call__(self, host):
        addresses = list(dict.fromkeys(self.system_resolver(host)))
        # An actual private answer is still blocked even if another record is a
        # Fake-IP. Only an otherwise public hostname with proxy-only fake records
        # may be re-resolved through the fixed authenticated providers.
        if not any(_is_fake_address(value) for value in addresses):
            return addresses
        if not public_hostname(host) or any(not (is_public_address(value) or _is_fake_address(value)) for value in addresses):
            return addresses
        host = host.lower().rstrip(".").encode("idna").decode("ascii")
        with self.lock:
            now = self.clock()
            cached = self.cache.get(host)
            if cached and cached[0] > now:
                if cached[1] is None:
                    raise self._failure()
                return list(cached[1])
            self.cache = {name: item for name, item in self.cache.items() if item[0] > now}
            self.lookup_times = [stamp for stamp in self.lookup_times if stamp > now - 60]
            for provider in DOH_PROVIDERS:
                # Also bound untrusted README documents containing many domains.
                if len(self.lookup_times) >= 32:
                    break
                self.lookup_times.append(now)
                try:
                    result = self.doh_lookup(host, provider)
                    ips = result["addresses"]
                    ttl = result["ttl"]
                    if (not isinstance(ips, list) or not 1 <= len(ips) <= 32 or not all(is_public_address(value) for value in ips)
                            or type(ttl) is not int or ttl < 0):
                        raise ValueError("Invalid public resolver answer")
                    ips = list(dict.fromkeys(ips))
                    self.cache[host] = (now + min(ttl, 300), ips)
                    return list(ips)
                except (OSError, ValueError, TypeError, KeyError, AttributeError, http.client.HTTPException):
                    continue
            self.cache[host] = (now + 15, None)
            raise self._failure()


class SafeHttpClient:
    def __init__(self, timeout=10, max_bytes=2 * 1024 * 1024, retries=2,
                 resolver=None, transport=None, sleeper=None, model_endpoint=False):
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.retries = min(2, max(0, retries))
        self.resolver = resolver or PublicDNSResolver()
        self.transport = transport or self._send
        self.sleeper = sleeper or time.sleep
        self.model_endpoint = model_endpoint

    def validate_url(self, url):
        try:
            parts = urlsplit(url)
            port = parts.port
            if self.model_endpoint:
                if parts.scheme != "https" or port == 0:
                    raise DiscoveryError("model_https", "模型地址需要使用 HTTPS。",
                                         "请配置模型服务的 HTTPS 地址。", status=502)
            elif port is not None and port != (443 if parts.scheme == "https" else 80):
                raise DiscoveryError("web_port", "采集来源没有使用标准网页端口。",
                                     "请使用默认端口的公开 HTTP 或 HTTPS 网页。")
            if (not isinstance(url, str) or len(url) > 4096 or parts.scheme not in ("http", "https")
                    or not parts.hostname or parts.username or parts.password
                    or any(ord(c) < 32 or ord(c) == 127 for c in url)
                    or not public_hostname(parts.hostname)):
                raise ValueError()
            ips = self.resolver(parts.hostname)
            if not ips or any(not is_public_address(ip) for ip in ips):
                raise ValueError()
            return parts, ips, port or (443 if parts.scheme == "https" else 80)
        except (ValueError, TypeError, AttributeError):
            raise DiscoveryError("unsafe_url", "来源地址不是可访问的公开 HTTP(S) 地址。", "请使用官方公开网页，不能使用本机、内网或带账号密码的地址。") from None
        except OSError:
            raise DiscoveryError("network_dns", "无法解析官方来源的域名。", "请检查网络或稍后重新采集；已有内容已保留。", status=502) from None

    def is_public_url(self, url):
        try:
            self.validate_url(url)
            return True
        except DiscoveryError:
            return False

    def _send(self, url, headers, method, data, resolved):
        parts, ips, port = resolved
        cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
        conn = cls(parts.hostname, port, timeout=self.timeout)
        # Keep TLS hostname/certificate verification on the original host while
        # connecting only to the public address that was validated above.
        conn._create_connection = lambda address, timeout=None, source_address=None: socket.create_connection(
            (ips[0], port), timeout, source_address)
        try:
            path = parts.path or "/"
            if parts.query:
                path += "?" + parts.query
            conn.request(method, path, body=data, headers=headers)
            response = conn.getresponse()
            response_headers = {key.lower(): value for key, value in response.getheaders()}
            length = response_headers.get("content-length", "")
            if length.isdigit() and int(length) > self.max_bytes:
                raise DiscoveryError("response_too_large", "官方来源返回的内容超过读取上限。", "请选择较小的 README 或官方首页；媒体文件无需下载。", status=502)
            body = response.read(self.max_bytes + 1)
            return Response(response.status, response_headers, body, url)
        finally:
            conn.close()

    def request(self, url, headers=None, method="GET", data=None, retries=None, *, allow_redirects=True):
        headers = dict(headers or {})
        headers.setdefault("User-Agent", "CreativeAtlasLocal/1.0")
        headers.setdefault("Accept-Encoding", "identity")
        auth_origin = None
        require_https = False
        attempts = self.retries if retries is None else min(self.retries, retries)
        for hop in range(4):
            resolved = self.validate_url(url)
            parts = resolved[0]
            if require_https and parts.scheme != "https":
                raise DiscoveryError("redirect_insecure", "来源跳转目标未使用 HTTPS。",
                                     "请改用最终的 HTTPS 官方地址。", status=502)
            require_https = parts.scheme == "https"
            if hop == 0:
                auth_origin = (parts.scheme, parts.hostname, parts.port)
            send_headers = dict(headers)
            if (parts.scheme, parts.hostname, parts.port) != auth_origin:
                send_headers = {key: value for key, value in send_headers.items() if key.lower() not in ("authorization", "cookie")}
            response = None
            for attempt in range(attempts + 1):
                try:
                    response = self.transport(url, headers=send_headers, method=method, data=data, resolved=resolved)
                    response.headers = {key.lower(): value for key, value in response.headers.items()}
                    if len(response.body) > self.max_bytes:
                        raise DiscoveryError("response_too_large", "官方来源返回的内容超过读取上限。", "请选择较小的 README 或官方首页；已有内容已保留。", status=502)
                    if response.status in (500, 502, 503, 504) and attempt < attempts and method == "GET":
                        self.sleeper(0.25 * (2 ** attempt))
                        continue
                    break
                except (socket.timeout, TimeoutError):
                    if attempt < attempts and method == "GET":
                        self.sleeper(0.25 * (2 ** attempt))
                        continue
                    raise DiscoveryError("network_timeout", "读取官方来源超时，本次内容尚未采集完成。", "请检查网络后重试；已有项目与已成功结果已保留。", status=504) from None
                except (OSError, http.client.HTTPException, ssl.SSLError):
                    if attempt < attempts and method == "GET":
                        self.sleeper(0.25 * (2 ** attempt))
                        continue
                    raise DiscoveryError("network_unavailable", "无法连接官方来源，本次内容尚未采集完成。", "请检查网络后重试；已有项目与已成功结果已保留。", status=502) from None
            if response.status in (301, 302, 303, 307, 308):
                location = response.headers.get("location")
                if not location or hop == 3:
                    raise DiscoveryError("redirect_limit", "官方来源的跳转次数过多或缺少目标地址。", "请使用最终的官方公开地址后重试。", status=502)
                # A POST may have already completed; never replay it on redirects.
                if not allow_redirects or method != "GET":
                    raise DiscoveryError("redirect_refused", "服务返回了写请求跳转，未自动重复请求。", "请检查配置中的最终 API 地址。", status=502)
                try:
                    url = urljoin(url, location)
                except ValueError:
                    raise DiscoveryError("redirect_invalid", "来源返回的跳转地址格式不正确。",
                                         "请检查官方地址后重试。", status=502) from None
                continue
            return response
