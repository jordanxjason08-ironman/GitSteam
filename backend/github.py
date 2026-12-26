import base64
import binascii
import json
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlencode, urlsplit

from .content import extract_media, parse_repository
from .errors import DiscoveryError
from .net import SafeHttpClient
from .timeutil import iso, utcnow


def ensure_public_repository(metadata):
    if metadata.get("private") or metadata.get("visibility") in ("private", "internal"):
        raise DiscoveryError("repository_private", "这个仓库不是公开仓库，尚未采集。",
                             "请提交公开的 GitHub 仓库地址；私有资料不会收录或发送给模型。",
                             field="repositories", status=403)


class GitHubClient:
    def __init__(self, http=None, token="", max_requests=36):
        self.http = http or SafeHttpClient()
        self.token = token
        self.max_requests = max_requests
        self.requests = 0
        self.rate_limits = {}

    def begin_batch(self):
        self.requests = 0

    def _api(self, path, raw=False, *, paginated=False):
        resource = "search" if path.startswith("/search/") else "core"
        quota = self.rate_limits.get(resource)
        if quota and quota["remaining"] <= (1 if resource == "search" else 6) and quota["reset"] > utcnow().timestamp():
            raise DiscoveryError("github_rate_limit", "GitHub 请求额度接近用尽，本批已停止继续请求。", "请等额度恢复后重试，或在本机配置 GITHUB_TOKEN。", status=429, retry_at=iso(datetime.fromtimestamp(quota["reset"], timezone.utc)))
        if self.requests >= self.max_requests:
            raise DiscoveryError("request_budget", "本批已达到官方来源请求上限。", "已成功结果已保留，请稍后用较小批量继续采集。", status=429)
        self.requests += 1
        headers = {"Accept": "application/vnd.github.raw+json" if raw else "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28"}
        if self.token:
            headers["Authorization"] = "Bearer " + self.token
        response = self.http.request("https://api.github.com" + path, headers=headers)
        remaining = response.headers.get("x-ratelimit-remaining")
        reset = response.headers.get("x-ratelimit-reset")
        if remaining and remaining.isdigit() and reset and reset.isdigit():
            self.rate_limits[resource] = {"remaining": int(remaining), "reset": int(reset)}
        if response.status == 429 or (response.status == 403 and (remaining == "0" or "rate limit" in response.text().lower() or "retry-after" in response.headers)):
            retry_at = None
            if reset and reset.isdigit():
                retry_at = iso(datetime.fromtimestamp(int(reset), timezone.utc))
            retry_after = response.headers.get("retry-after", "")
            if retry_after.isdigit():
                retry_at = iso(utcnow() + timedelta(seconds=int(retry_after)))
            elif retry_after:
                try:
                    retry_at = iso(parsedate_to_datetime(retry_after))
                except (ValueError, TypeError, OverflowError):
                    pass
            raise DiscoveryError("github_rate_limit", "GitHub 暂时限制了本次请求，后续仓库尚未采集。", "请在额度恢复后重试；已成功结果已保留。", status=429, retry_at=retry_at)
        if response.status == 404:
            raise DiscoveryError("repository_not_found", "GitHub 上没有找到这个公开仓库或 README。", "请检查 owner/repo 的拼写和公开访问权限后重试。", field="repositories", status=404)
        if response.status == 401:
            raise DiscoveryError("github_token_invalid", "本机配置的 GitHub Token 未通过验证。", "请更新 .env 中的 GITHUB_TOKEN，或移除它后以匿名方式重试。", status=502)
        if response.status >= 400:
            raise DiscoveryError("github_response", "GitHub 未能提供本次公开资料（HTTP %s）。" % response.status, "请稍后重试；已有项目与已成功结果已保留。", status=502)
        if raw:
            return response.text()
        try:
            result = json.loads(response.body)
        except (ValueError, UnicodeDecodeError):
            raise DiscoveryError("github_invalid_json", "GitHub 返回的资料格式不完整。", "请稍后重新采集；已有结果已保留。", status=502) from None
        if not isinstance(result, list if paginated else dict):
            raise DiscoveryError("github_invalid_json", "GitHub 返回的资料格式不正确。", "请稍后重新采集。", status=502)
        if paginated:
            # Only take the pagination signal. Never follow a URL from Link.
            return result, 'rel="next"' in response.headers.get("link", "")
        return result

    def release_page(self, full_name, page):
        return self._api("/repos/%s/releases?per_page=25&page=%d" %
                         (parse_repository(full_name), page), paginated=True)

    def latest_release(self, full_name):
        try:
            return self._api("/repos/%s/releases/latest" % parse_repository(full_name))
        except DiscoveryError as exc:
            if exc.code == "repository_not_found":
                return None
            raise

    def repository(self, full_name):
        full_name = parse_repository(full_name)
        metadata = self._api("/repos/" + full_name)
        ensure_public_repository(metadata)
        canonical = parse_repository(metadata.get("full_name"))
        if not isinstance(metadata.get("name"), str) or not metadata.get("name"):
            raise DiscoveryError("github_invalid_repository", "GitHub 仓库缺少名称，尚未收录。", "请稍后重新采集或检查仓库地址。", status=502)
        metadata["full_name"] = canonical
        return metadata

    def search(self, queries, max_repos, known=None, now=None):
        recent = ((now or utcnow()) - timedelta(days=90)).date().isoformat()
        seen = {name.lower() for name in (known or [])}
        found = []
        for query in queries:
            query = query.replace("{recent}", recent)
            result = self._api("/search/repositories?" + urlencode({"q": query, "sort": "updated", "order": "desc", "per_page": min(30, max_repos * 3)}))
            items = result.get("items")
            if not isinstance(items, list):
                raise DiscoveryError("github_invalid_search", "GitHub 搜索结果格式不正确。", "请稍后重新运行发现任务。", status=502)
            for item in items:
                if not isinstance(item, dict):
                    continue
                if item.get("private") or item.get("visibility") in ("private", "internal"):
                    continue
                try:
                    name = parse_repository(item.get("full_name"))
                except DiscoveryError:
                    continue
                if name.lower() in seen:
                    continue
                seen.add(name.lower())
                found.append(item)
                if len(found) >= max_repos:
                    return found
        return found

    def collect(self, full_name, metadata=None):
        metadata = metadata or self.repository(full_name)
        ensure_public_repository(metadata)
        full_name = parse_repository(metadata.get("full_name"))
        branch = metadata.get("default_branch") or "main"
        readme_url = "https://github.com/%s/blob/%s/README.md" % (full_name, quote(branch, safe=""))
        warnings = []
        try:
            readme_data = self._api("/repos/%s/readme" % full_name)
            encoded = readme_data.get("content")
            if readme_data.get("encoding") != "base64" or not isinstance(encoded, str):
                raise DiscoveryError("readme_invalid_format", "GitHub README 内容不完整或超过可读取范围。", "请打开仓库官方说明确认内容，稍后再采集。", status=502)
            try:
                readme = base64.b64decode(encoded.replace("\n", ""), validate=True).decode("utf-8", errors="replace")
            except (ValueError, binascii.Error):
                raise DiscoveryError("readme_invalid_format", "GitHub README 编码不正确，未使用该内容。", "请稍后重新采集这个仓库。", status=502) from None
            readme_path = readme_data.get("path") or "README.md"
            if not isinstance(readme_path, str) or any(part in (".", "..") for part in readme_path.split("/")):
                raise DiscoveryError("readme_invalid_path", "GitHub README 路径不正确。", "请稍后重新采集这个仓库。", status=502)
            readme_url = "https://github.com/%s/blob/%s/%s" % (full_name, quote(branch, safe=""), quote(readme_path, safe="/"))
        except DiscoveryError as exc:
            if exc.code != "repository_not_found":
                raise
            readme = ""
            warnings.append("仓库未提供可读取的 README，需补充使用说明。")
        result = extract_media(readme, readme_url, full_name, branch, is_public=self.http.is_public_url)
        sources = [{"url": readme_url, "title": "GitHub README"}]
        homepage = metadata.get("homepage")
        if isinstance(homepage, str) and homepage.strip():
            try:
                self.http.validate_url(homepage)
                if urlsplit(homepage).hostname not in ("github.com", "api.github.com"):
                    if self.requests >= self.max_requests:
                        raise DiscoveryError("request_budget", "本批请求上限已到，未继续读取官网。", "可稍后再次采集。")
                    self.requests += 1
                    response = self.http.request(homepage, headers={"Accept": "text/html"})
                    if response.status >= 400:
                        raise DiscoveryError("homepage_response", "官方首页暂时无法读取（HTTP %s）。" % response.status, "可打开 README 查看已收集资料。")
                    content_type = response.headers.get("content-type", "text/html").lower()
                    if "html" in content_type:
                        extra = extract_media(response.text(), response.url, is_public=self.http.is_public_url)
                        seen = {item["url"] for item in result["media"]}
                        result["media"].extend(item for item in extra["media"] if item["url"] not in seen)
                        result["media"] = result["media"][:40]
                        result["liveDemos"].extend(extra["liveDemos"])
                    sources.append({"url": response.url, "title": "仓库声明的官方首页"})
                    if not any(item["url"] == response.url for item in result["liveDemos"]):
                        result["liveDemos"].insert(0, {"url": response.url, "title": "打开官方首页与体验入口", "embeddable": False})
            except DiscoveryError as exc:
                warnings.append("官方首页未完成读取：" + exc.message)
        result.update({"metadata": metadata, "readme": readme, "readmeUrl": readme_url,
                       "sources": sources, "warnings": warnings})
        return result


def repository_snapshot(metadata, checked_at=None):
    license_info = metadata.get("license")
    license_name = license_info.get("spdx_id") if isinstance(license_info, dict) else None
    return {"fullName": metadata["full_name"], "url": metadata.get("html_url") or "https://github.com/" + metadata["full_name"],
            "stars": metadata.get("stargazers_count") or 0, "forks": metadata.get("forks_count") or 0,
            "language": metadata.get("language"), "createdAt": metadata.get("created_at"),
            "pushedAt": metadata.get("pushed_at"), "updatedAt": metadata.get("updated_at"),
            "license": license_name, "archived": metadata.get("archived") is True, "checkedAt": checked_at or iso()}
