import functools
import hmac
import ipaddress
import json
import re
import secrets
import socket
import sys
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .accounts import Accounts, DAY, LIFETIME
from .github_account import CALLBACK, FLOW_TTL, GitHubAccess
from .errors import DiscoveryError
from . import seo
from .traffic import TrafficStore


def _traffic_report(traffic, accounts, days):
    """Join only counts by Beijing time. Daily unique counts remain independent."""
    summary = traffic.summary(days)
    first = max(summary["from"], summary["startedAt"][:10])
    summary["accounts"], registrations, history = accounts.counts(first, summary["to"], timeline=True)
    summary["accountStartedAt"] = history["startedAt"]
    summary["starReminder"] = accounts.reminder_report()
    observed = {(row["date"], row["hour"]): row for row in summary["hourly"]}
    start, end = summary["hourlyStartedAt"][:13], summary["asOf"][:13]
    summary["hourly"] = []
    summary["totals"]["newStars"] = 0
    for day in summary["daily"]:
        date = day["date"]
        day.update(registrations=registrations.get(date, 0), newStars=None, closing=None)
        for hour in range(24):
            stamp = f"{date}T{hour:02d}"
            if stamp > end:
                break
            slot = {"date": date, "hour": hour}
            if stamp >= start:
                slot.update(observed.get((date, hour)) or
                            dict(visitors=0, engaged=0, views=0, projects=0, downloads=0, repositories=0))
            if "returnStartedAt" in summary and stamp >= summary["returnStartedAt"][:13]:
                slot.setdefault("trackedVisitors", 0)
                slot.setdefault("returning", 0)
            account = history["hours"].get(stamp)
            if account is not None:
                slot.update(account)
                day["closing"] = {key: account[key] for key in ("members", "stars", "starredMembers", "githubLinked")}
                day["newStars"] = (day["newStars"] or 0) + account["newStars"]
                summary["totals"]["newStars"] += account["newStars"]
            if stamp >= start or account is not None:
                summary["hourly"].append(slot)
    return summary


class LocalHTTPServer(ThreadingHTTPServer):
    # Browsers request groups of small preview files in parallel.
    request_queue_size = 32
    daemon_threads = True
    allow_reuse_address = True


class AtlasHandler(SimpleHTTPRequestHandler):
    server_version = "CreativeAtlasLocal/1.0"

    def __init__(self, *args, service=None, **kwargs):
        self.service = service
        super().__init__(*args, directory=str(service.config.root / "dist"), **kwargs)

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, format, *args):
        # Request payloads, URLs, headers and errors may contain credentials.
        # The HTTP result is visible in the UI; never echo those values here.
        pass

    def end_headers(self):
        if hasattr(self, "_account_cookie"):
            self.send_header("Set-Cookie", self._account_cookie)
        if self.path.startswith("/api/") or self.path.startswith("/manage"):
            self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Cache-Control", "public, max-age=31536000, immutable"
                         if getattr(self, "_preview_hit", False) else "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def _check_local_request(self):
        hosts = self.headers.get_all("Host", [])
        try:
            if len(hosts) != 1:
                raise ValueError()
            host = hosts[0]
            parsed = urlsplit("http://" + host)
            if (parsed.hostname not in ("127.0.0.1", "localhost", "::1") or parsed.username or parsed.password
                    or parsed.path or parsed.query or parsed.fragment
                    or (parsed.port or 80) != self.server.server_port):
                raise ValueError()
        except ValueError:
            raise DiscoveryError("external_host", "后台只接受当前本机预览地址的请求。", "请通过本机 127.0.0.1 或 localhost 预览入口操作。", status=403) from None
        origins = self.headers.get_all("Origin", [])
        if origins and origins != ["http://" + host]:
            raise DiscoveryError("external_origin", "来自其他网页的请求已被拒绝。", "请回到当前本机预览页重新操作。", status=403)
        if (self.headers.get("Sec-Fetch-Site", "").lower() == "cross-site"
                and not (self.command == "GET" and self.path.partition("?")[0] == CALLBACK)
                and not (self.command in ("GET", "HEAD") and seo.is_public_path(self.path.partition("?")[0]))):
            raise DiscoveryError("external_origin", "来自其他网页的请求已被拒绝。", "请回到当前本机预览页重新操作。", status=403)
        if not self.path.startswith("/") or self.path.startswith("//"):
            raise DiscoveryError("invalid_path", "请求路径不正确。", "请刷新当前预览页后重试。", status=400)

    def _json(self, status, value, head=False):
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if not head:
            self.wfile.write(raw)

    def _read_cookie(self, key):
        values = [part.strip()[len(key)+1:] for header in self.headers.get_all("Cookie", [])
                  for part in header.split(";") if part.strip().startswith(key + "=")]
        return values[0] if len(values) == 1 and re.fullmatch(r"[\w-]{43}", values[0], re.ASCII) else ""

    def _require_management(self):
        # Production requires both the private proxy channel and a live owner session.
        key = self.server.owner_key
        if key is not None:
            supplied = self.headers.get_all("X-Atlas-Management-Session", [])
            if len(supplied) != 1 or not hmac.compare_digest(supplied[0].encode("latin-1"), key):
                raise DiscoveryError("management_required", "此操作需要站点管理权限。",
                                     "请从本站管理入口重新进入。", status=403)
            if (self.headers.get_all("X-Forwarded-Proto") != ["https"] or
                    not self.server.accounts.is_owner(self._read_cookie("__Host-atlas"))):
                raise DiscoveryError("management_required", "当前登录无法访问管理后台。",
                                     "请回首页登录已绑定的站主账号，再从管理入口进入。", status=403)
        if self.command == "POST" and (not self.headers.get("Origin")
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"
                or (key is not None and self.headers.get_all("X-Atlas-Client") != ["web"])):
            raise DiscoveryError("management_origin", "未能确认管理操作来自本站。",
                                 "请刷新管理页面后重新提交。", status=403)

    def list_directory(self, path):
        self.send_error(404, "File not found")

    def _error(self, exc, head=False):
        if not isinstance(exc, DiscoveryError):
            if self.path.startswith("/api/account/"):
                ref = uuid.uuid4().hex[:12]
                print("account request failed", ref, type(exc).__name__, file=sys.stderr)
                error = DiscoveryError("account_unavailable", "暂时无法确认账号操作结果。",
                                       "请刷新页面核对。如仍有问题，请向站点管理员提供编号 " + ref + "。", status=503)
                return self._json(503, {"error": error.as_dict(ref)}, head=head)
            ref = uuid.uuid4().hex[:12]
            print("catalog request failed", ref, type(exc).__name__, file=sys.stderr)
            error = DiscoveryError("local_server_error", "暂时无法确认本次操作结果。",
                                   "请保留输入并刷新核对。若仍有问题，请向管理员提供问题编号。", status=500)
            return self._json(500, {"error": error.as_dict(ref)}, head=head)
        self._json(exc.status, {"error": exc.as_dict()}, head=head)

    def _read_json(self, limit=65536):
        content_type = self.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
        if content_type != "application/json":
            raise DiscoveryError("json_required", "写入请求必须使用 application/json。", "请从内容更新页重新提交，已有输入仍保留。", status=415)
        if self.headers.get("Transfer-Encoding"):
            raise DiscoveryError("invalid_body", "不支持分块请求正文。", "请使用带 Content-Length 的 JSON 请求重试。")
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not lengths[0].isdigit():
            raise DiscoveryError("invalid_body_length", "请求缺少正确的 JSON 正文长度。", "请重新提交本次操作。", status=411)
        length = int(lengths[0])
        if not 0 < length <= limit:
            raise DiscoveryError("body_too_large", "JSON 请求正文需要 1 至 %s 字节。" % limit, "请缩小本批输入后重试。", status=413)
        raw = self.rfile.read(length)
        if len(raw) != length:
            raise DiscoveryError("incomplete_body", "JSON 请求没有完整传输。", "请检查连接并重新提交，已有内容已保留。")

        def pairs(items):
            result = {}
            for key, value in items:
                if key in result:
                    raise ValueError("duplicate JSON key")
                result[key] = value
            return result

        def invalid_constant(value):
            raise ValueError("non-finite JSON number")

        try:
            result = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=invalid_constant)
        except (ValueError, UnicodeDecodeError, RecursionError):
            raise DiscoveryError("invalid_json", "请求正文不是完整、无重复字段的 JSON。", "请检查输入格式后重新提交，已有内容尚未改动。") from None
        if not isinstance(result, dict):
            raise DiscoveryError("invalid_json_object", "请求正文必须是 JSON 对象。", "请用对象形式提交本次设置或仓库列表。")
        return result

    def _account(self, path, head=False):
        # Only our loopback reverse proxy provides the sanitized pair of headers.
        secure = self.server.owner_key is not None or "X-Forwarded-Proto" in self.headers or "X-Real-IP" in self.headers
        address = self.client_address[0]
        registration_ip = address
        if secure:
            ips = self.headers.get_all("X-Real-IP", [])
            try:
                if (self.headers.get_all("X-Forwarded-Proto") != ["https"] or len(ips) != 1
                        or "%" in ips[0] or not ipaddress.ip_address(address).is_loopback):
                    raise ValueError
                ip = ipaddress.ip_address(ips[0])
            except ValueError:
                raise DiscoveryError("https_required", "无法验证账号请求的安全连接或来源地址。",
                                     "请通过本站 HTTPS 页面重新提交。", status=403) from None
            # Keep the full address for new accounts only. Throttle IPv6 by network.
            registration_ip = str(ip)
            address = str(ip if ip.version == 4 else ipaddress.ip_network((ip, 64), strict=False))
        name = "__Host-atlas" if secure else "atlas-local-" + str(self.server.server_port)
        if self.command == "GET" and path == CALLBACK:
            self.server.accounts.require_github()
            # External navigation receives a static document. Only its same-origin POST
            # gets Strict cookies. No interpolated query data or third-party scripts.
            page = """<!doctype html><html lang="zh-CN" data-region="auto"><meta charset="utf-8">
                <meta name="referrer" content="no-referrer"><meta name="color-scheme" content="dark">
                <meta name="viewport" content="width=device-width,initial-scale=1">
                <title data-en="Sign in with GitHub · GitSteam">GitHub 登录 · GitSteam</title><link rel="stylesheet" href="/account.css?v=20261222-rail1">
                <body class="github-callback"><main><h1>GitSteam</h1>
                <p id="github-result" role="status" data-en="Checking GitHub authorization…">正在确认 GitHub 授权…</p><a href="/" data-en="Back to GitSteam">返回 GitSteam</a></main>
                <script src="/locales.js?v=20261228-usage1" defer></script>
                <script src="/i18n.js?v=20261219-manage1" defer></script>
                <script src="/account.js?v=20261228-usage1" defer></script></body></html>""".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(page)))
            self.end_headers()
            return self.wfile.write(page)

        token = self._read_cookie(name)
        if "?" in self.path or "#" in self.path:
            raise DiscoveryError("invalid_query", "账号操作不接受网址参数。", "请在页面表单中提交。")
        if self.command != "POST":
            if path != "/api/account/session":
                raise DiscoveryError("account_method", "请使用表单提交账号操作。", "请返回网站重试。", status=405)
            return self._json(200, self.server.accounts.session(token), head=head)
        if (not self.headers.get("Origin") or self.headers.get_all("X-Atlas-Client") != ["web"]
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
            raise DiscoveryError("account_origin", "账号请求没有通过本站来源校验。", "请刷新本站页面后再试。", status=403)
        stamp = self.headers.get("X-Atlas-Context", "")
        if not re.fullmatch(r"[a-f0-9]{64}", stamp):
            stamp = ""
        data = self._read_json(limit=4096)
        action = path[len("/api/account/"):]
        lifetime = LIFETIME
        if action in ("feedback", "feedback/mine"):
            lifetime = 30 * DAY
            guest = self._read_cookie(name + "-feedback") if not stamp else ""
            new_guest = not stamp and not guest
            if new_guest:
                guest = secrets.token_urlsafe(32)
            if action == "feedback/mine":
                state = self.server.accounts.my_feedback(data, token, stamp, guest)
            else:
                state, _ = self.server.accounts.post(action, data, token, stamp, address, guest=guest)
            name += "-feedback"
            cookie = guest if new_guest or (guest and action == "feedback") else None
        elif action == "github/start":
            state, cookie = self.server.accounts.begin_github(data, token, stamp, address)
            name += "-gh"
            lifetime = FLOW_TTL
        elif action == "github/finish":
            state, cookie = self.server.accounts.finish_github(data, token, self._read_cookie(name + "-gh"),
                                                                registration_ip=registration_ip)
        else:
            state, cookie = self.server.accounts.post(action, data, token, stamp, address,
                                                      registration_ip=registration_ip)
        if cookie is not None:
            self._account_cookie = ("%s=%s; Path=/; Max-Age=%d; HttpOnly; SameSite=Strict%s" %
                                    (name, cookie, lifetime if cookie else 0, "; Secure" if secure else ""))
        return self._json(200, state)

    def _traffic(self):
        if self.server.traffic is None:
            raise DiscoveryError("traffic_unavailable", "流量库暂时无法打开。",
                                 "请检查统计库的权限和可用空间，恢复后重启本站服务。", status=503)
        return self.server.traffic

    def _record_traffic(self):
        if (self.path != "/api/traffic" or not self.headers.get("Origin")
                or self.headers.get_all("X-Atlas-Client") != ["web"]
                or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
            raise DiscoveryError("traffic_origin", "统计请求未通过本站来源校验。",
                                 "请在本站页面正常浏览，无需手动重试。", status=403)
        store = self._traffic()
        payload = self._read_json(limit=512)
        # Only the production proxy replaces X-Real-IP with its direct peer.
        ips = self.headers.get_all("X-Real-IP", [])
        region = ""
        if (self.server.owner_key is not None and len(ips) == 1
                and self.headers.get_all("X-Forwarded-Proto") == ["https"]):
            region = self.server.regions.lookup(ips[0])
        return self._json(200, store.record(payload, region=region))

    def _public_page(self, path, head):
        catalog = {} if path == "/robots.txt" else self.service.catalog()
        page = seo.render(path, self.server.template, catalog)
        if page is None:
            self.send_error(404, "Project not found")
            return
        mime, content = page
        return self._document(200, content, head, mime)

    def _document(self, status, content, head, mime="text/html"):
        raw = content.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        if not head:
            self.wfile.write(raw)

    def _get(self, head=False):
        try:
            self._check_local_request()
            path = urlsplit(self.path).path
            if path.startswith("/previews/"):
                data = self.service.previews.read(path[len("/previews/"):])
                if data is None:
                    self.send_error(404)
                    return
                self._preview_hit = True
                self.send_response(200)
                self.send_header("Content-Type", "image/webp")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                if not head:
                    self.wfile.write(data)
                return
            if seo.is_public_path(path) and self.server.template:
                return self._public_page(path, head)
            if path == "/manage":
                if self.server.owner_key is None:
                    self.path = "/index.html"
                else:
                    try:
                        self._require_management()
                    except DiscoveryError as exc:
                        if exc.code != "management_required":
                            raise
                        body = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                                '<meta name="color-scheme" content="dark"><title>GitSteam</title>'
                                '<main><h1>仅站主可访问管理后台</h1><p>请回首页登录已绑定的站主账号。</p>'
                                '<a href="/">返回 GitSteam 首页</a></main></html>')
                        return self._document(403, body, head)
                    if not self.server.template:
                        raise DiscoveryError("management_unavailable", "管理页面暂时不可用。", "请稍后重试。", status=503)
                    return self._document(200, self.server.template, head)
            if path.startswith("/api/account/"):
                return self._account(path, head)
            if path == "/api/catalog":
                query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                if "downloads" in query or "releasePage" in query:
                    ids = query.get("downloads", [])
                    if len(ids) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", ids[0]):
                        raise DiscoveryError("invalid_project", "下载请求缺少有效的项目编号。", "请从项目详情重新打开下载窗口。", field="downloads")
                    pages = query.get("releasePage")
                    if pages is not None and (len(pages) != 1 or not re.fullmatch(r"[1-9][0-9]{0,4}", pages[0])):
                        raise DiscoveryError("invalid_release_page", "版本列表页码必须是 1 到 99999 的整数。",
                                             "请重新打开「所有版本」，从第一页开始查看。", field="releasePage")
                    return self._json(200, self.service.downloads(ids[0], int(pages[0]) if pages else None), head=head)
                return self._json(200, self.service.catalog(), head=head)
            if path == "/api/discovery/status":
                return self._json(200, {"catalogVersion": self.service.store.get_meta("catalogVersion", 1)}, head=head)
            if path.startswith("/api/discovery/"):
                self._require_management()
            if path == "/api/discovery/reviews":
                return self._json(200, self.service.store.reviews(), head=head)
            if path == "/api/discovery/feedback":
                query = urlsplit(self.path).query
                if query and not re.fullmatch(r"before=[1-9][0-9]{0,17}", query):
                    raise DiscoveryError("invalid_cursor", "反馈分页位置无效。", "请刷新收件箱。", field="before")
                before = int(query[7:]) if query else None
                return self._json(200, self.server.accounts.feedback_inbox(before), head=head)
            if path == "/api/discovery/registrations":
                params = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                pages = params.get("page", [])
                if params and (set(params) != {"page"} or len(pages) != 1
                               or not re.fullmatch(r"[1-9][0-9]{0,8}", pages[0])):
                    raise DiscoveryError("invalid_page", "注册明细页码必须是正整数。",
                                         "请从注册地区重新打开明细。", field="page")
                return self._json(200, self.server.accounts.registration_report(
                    int(pages[0]) if pages else None), head=head)
            if path == "/api/discovery/traffic":
                params = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
                days = params.get("days", ["7"])
                if set(params) - {"days"} or len(days) != 1 or days[0] not in ("1", "7", "30"):
                    raise DiscoveryError("invalid_window", "统计天数不正确。",
                                         "请选择今天、近 7 天或近 30 天。", field="days")
                summary = _traffic_report(self._traffic(), self.server.accounts, int(days[0]))
                return self._json(200, summary, head=head)
            if path == "/api/discovery/management":
                return self._json(200, self.service.status(), head=head)
            if path == "/api/discovery/candidates":
                return self._json(200, self.service.candidates(), head=head)
            match = re.fullmatch(r"/api/discovery/jobs/([A-Za-z0-9_-]+)", path)
            if match:
                return self._json(200, {"job": self.service.get_job(match.group(1))}, head=head)
            if path.startswith("/api/") or self.server.owner_key is not None:
                raise DiscoveryError("api_not_found", "没有这个后台接口。", "请刷新预览页，确认页面与后台版本一致。", status=404)
            # Do not follow a dist symlink outside the served directory.
            root = Path(self.directory).resolve()
            candidate = Path(super().translate_path(self.path)).resolve()
            try:
                candidate.relative_to(root)
            except ValueError:
                raise DiscoveryError("invalid_static_path", "无法读取这个页面路径。", "请返回预览首页。", status=404)
            return super().do_HEAD() if head else super().do_GET()
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            return self._error(exc, head=head)

    def do_GET(self):
        self._get()

    def do_HEAD(self):
        self._get(head=True)

    def do_POST(self):
        try:
            self._check_local_request()
            path = urlsplit(self.path).path
            if path.startswith("/api/account/"):
                return self._account(path)
            if path == "/api/traffic":
                return self._record_traffic()
            self._require_management()
            data = self._read_json()
            if path == "/api/discovery/registrations/stars":
                if data or urlsplit(self.path).query:
                    raise DiscoveryError("unexpected_fields", "点星核对只用于 GitSteam 仓库，无需填写参数。",
                                         "请收起注册地区后重新打开。")
                return self._json(200, self.server.accounts.check_registration_stars(
                    self._read_cookie("__Host-atlas")))
            if path == "/api/discovery/feedback/reply":
                return self._json(200, self.server.accounts.reply_feedback(data))
            if path == "/api/discovery/settings":
                return self._json(200, self.service.update_settings(data))
            if path == "/api/discovery/featured":
                return self._json(200, self.service.store.update_featured(data))
            if path == "/api/discovery/reviews":
                return self._json(200, self.service.store.review(data))
            if path == "/api/discovery/run":
                keys = self.headers.get_all("Idempotency-Key", [])
                if len(keys) > 1:
                    raise DiscoveryError("invalid_idempotency_key", "请求编号不能重复出现。", "请重新生成一个请求编号后提交。", field="Idempotency-Key")
                job, created = self.service.submit(data, keys[0] if keys else None)
                return self._json(202 if created else 200, {"job": job})
            match = re.fullmatch(r"/api/discovery/candidates/([A-Za-z0-9_-]+)/(publish|dismiss)", path)
            if match:
                if data:
                    raise DiscoveryError("unexpected_fields", "候选操作不需要额外输入字段。", "请刷新候选列表后重新点击操作。")
                if match.group(2) == "publish":
                    return self._json(200, {"project": self.service.publish(match.group(1))})
                return self._json(200, self.service.dismiss(match.group(1)))
            raise DiscoveryError("api_not_found", "没有这个后台接口。", "请刷新预览页，确认页面与后台版本一致。", status=404)
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:
            return self._error(exc)

    def do_OPTIONS(self):
        self._error(DiscoveryError("cors_not_allowed", "后台不接受跨站预检请求。", "请从当前本机预览页操作。", status=403))


def make_server(service, host="127.0.0.1", port=4183, *, owner_key=None):
    if owner_key is not None and not re.fullmatch(rb"[0-9a-f]{64}", owner_key):
        raise ValueError("生产管理通道配置无效。")
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("本机后台只允许绑定 127.0.0.1、localhost 或 ::1。")
    if type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("端口必须是 0 至 65535 的整数。")
    server_class = LocalHTTPServer
    if host == "::1":
        class IPv6LocalHTTPServer(LocalHTTPServer):
            address_family = socket.AF_INET6
        server_class = IPv6LocalHTTPServer
    accounts = Accounts(service, github=GitHubAccess.configured() if owner_key is not None else None)
    server = server_class((host, port), functools.partial(AtlasHandler, service=service))
    template = service.config.root / "dist" / "index.html"
    server.template = template.read_text(encoding="utf-8") if template.is_file() else ""
    if 'id="project-content"' not in server.template:
        server.template = ""
    try:
        server.traffic = TrafficStore(service.config.database_path.with_name("traffic.sqlite3"))
    except (OSError, ValueError, DiscoveryError) as exc:
        print("traffic unavailable", type(exc).__name__, file=sys.stderr)
        server.traffic = None
    server.accounts = accounts
    server.regions = accounts.regions
    server.owner_key = owner_key
    return server
