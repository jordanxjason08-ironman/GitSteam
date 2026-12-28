"""Check the deployed boundary; credentials stay in a local 0600 config file."""
import argparse
import json
import re
import time
import uuid
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


class ExactRoutes(HTTPRedirectHandler):
    """A redirect is a failed check. Never resend owner credentials to another URL."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def main():
    parser = argparse.ArgumentParser()
    if not __debug__:
        parser.error("Public checks require assertions. Run Python without -O or PYTHONOPTIMIZE.")
    parser.add_argument("--url", default="https://gitsteam.example.com")
    parser.add_argument("--credentials-file", type=Path)
    parser.add_argument("--collect", help="Explicitly run one real repository collection")
    args = parser.parse_args()
    base = urlsplit(args.url)
    if (base.scheme != "https" or not base.hostname or base.username is not None
            or base.password is not None or base.path not in ("", "/") or base.query or base.fragment):
        parser.error("Use an HTTPS origin without credentials, path, query or fragment.")
    client = build_opener(ExactRoutes)
    if args.credentials_file and (args.credentials_file.stat().st_mode & 0o077):
        raise ValueError("Owner credential file needs private permissions (0600)")
    credentials = json.loads(args.credentials_file.read_text()) if args.credentials_file else None
    if args.credentials_file:
        if not isinstance(credentials, dict) or not isinstance(credentials.get("url"), str):
            parser.error("The private file must specify the owner's HTTPS origin in url.")
        owner = urlsplit(credentials["url"])
        if (base.scheme, base.hostname, base.port) != (owner.scheme, owner.hostname, owner.port):
            parser.error("Credentials belong to another origin. Check --url and --credentials-file.")

        if (not isinstance(credentials.get("session"), str)
                or not re.fullmatch(r"[A-Za-z0-9_-]{43}", credentials["session"])):
            parser.error("Owner checks require a current owner session, not a Basic password.")

    def request(path, data=None, authenticated=False, origin=None, key=None):
        headers = {"Accept": "application/json"}
        if authenticated:
            if not credentials:
                raise ValueError("A private credential file is required")
            headers["Cookie"] = "__Host-atlas=" + credentials["session"]
        if data is not None:
            headers["Content-Type"] = "application/json"
            headers["X-Atlas-Client"] = "web"
        if origin:
            headers["Origin"] = origin
        if key:
            headers["Idempotency-Key"] = key
        req = Request(args.url.rstrip("/") + path, headers=headers,
                      data=json.dumps(data).encode() if data is not None else None)
        try:
            response = client.open(req, timeout=20)
        except HTTPError as exc:
            response = exc
        with response:
            raw = response.read(4 * 1024 * 1024)
            try:
                body = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                body = None
            return response.code, body, response.headers

    status, catalog, _ = request("/api/catalog")
    assert status == 200 and len(catalog["projects"]) >= 16, "Public catalog unavailable"
    project_count = len(catalog["projects"])
    featured = catalog["featuredIds"]
    eligible = {p["id"] for p in catalog["projects"] if not p.get("archived")}
    assert len(set(featured)) == len(featured) == min(5, len(eligible)) and set(featured) <= eligible
    media_count = sum(len(p["media"]) for p in catalog["projects"])
    ready = next((m for p in catalog["projects"] for m in p["media"] if m.get("preview")), None)
    if ready:
        for field, suffix in (("preview", ""), ("thumbnail", "-sm")):
            path = ready[field]
            assert re.fullmatch(r"/previews/[a-f0-9]{64}" + suffix + r"\.webp", path)
            code, _, headers = request(path)
            assert code == 200 and headers.get_content_type() == "image/webp"
            assert "immutable" in headers.get("Cache-Control", "") and not headers.get("Set-Cookie")
    assert request("/previews/index.json")[0] == 404, "Preview index must remain private"
    code, public, _ = request("/api/discovery/status")
    assert code == 200 and set(public) == {"catalogVersion"}, "Public polling must only expose catalogVersion"
    for path, data in [("/manage", None), ("/api/discovery/traffic", None), ("/api/discovery/feedback", None),
                       ("/api/discovery/registrations", None), ("/api/discovery/registrations?page=1", None),
                       ("/api/discovery/registrations/stars", {}), ("/api/discovery/management", None), ("/api/discovery/candidates", None),
                       ("/api/discovery/reviews", None), ("/api/discovery/reviews", {}),
                       ("/api/discovery/run", {"repositories": ["flowith-ai/vibe-puppet"]}),
                       ("/api/discovery/featured", {"pins": []}), ("/api/discovery/settings", {"threshold": 0})]:
        code, _, headers = request(path, data)
        assert code == 403 and not headers.get("WWW-Authenticate"), path + " must deny access without a password challenge"
    time.sleep(2)  # Allow the management request burst to drain before authenticated checks.
    code, account, headers = request("/api/account/session")
    # Accept legacy and combined sign-in versions. A guest must not receive
    # identifiers, authorization data, saved projects or any unexpected field.
    guest = {"user": None, "favorites": []}
    if "githubEnabled" in account:
        assert account["githubEnabled"] is True
        guest["githubEnabled"] = True
        if "githubSyncAvailable" in account:
            assert type(account["githubSyncAvailable"]) is bool
            guest["githubSyncAvailable"] = account["githubSyncAvailable"]
    assert code == 200 and account == guest, "Guest session must not contain member data"
    assert "no-store" in headers.get("Cache-Control",""), "Account state must not be cached"
    assert "frame-ancestors 'none'" in headers.get("Content-Security-Policy",""), "Expected framing protection"
    for action, body, reason in (("login", {"username": "check"}, "unexpected_fields"),
                                 ("feedback", {"requestKey": "0"*32, "message": " "}, "feedback_empty"),
                                 ("register", {"username": "check"}, "invalid_contact"),
                                 ("migrate", {"username": "check", "contact": "invalid"}, "invalid_contact")):
        code, error, headers = request("/api/account/" + action, body, origin=args.url.rstrip("/"))
        assert code == 400 and error["error"]["code"] == reason and not headers.get("Set-Cookie")
        assert error["error"]["action"] and (reason != "invalid_contact" or error["error"]["field"] == "contact")
    assert request("/api/account/migrate", {}, origin="https://untrusted.invalid")[0] == 403
    for path in ["/.env", "/.work/discovery.sqlite3", "/.work/accounts.sqlite3", "/.work/accounts.key", "/.work/traffic.sqlite3", "/backend/httpd.py"]:
        assert request(path)[0] in (403, 404), path + " must not be served"
    print("Public catalog:", project_count, "projects /", media_count, "media; private routes protected.")

    if credentials:
        assert request("/manage", authenticated=True)[0] == 200, "Owner page unavailable"
        code, inbox, headers = request("/api/discovery/feedback", authenticated=True)
        assert code == 200 and "no-store" in headers.get("Cache-Control", "")
        assert isinstance(inbox["items"], list) and isinstance(inbox["more"], bool)
        assert all({"email", "demo", "replies"} <= row.keys() for row in inbox["items"])
        code, error, _ = request("/api/discovery/feedback/reply", {}, True, args.url)
        assert code == 400 and error["error"]["field"] == "id"
        code, status, _ = request("/api/discovery/management", authenticated=True)
        assert code == 200 and "settings" in status and "activeJob" in status, "Owner status unavailable"
        if status["catalogVersion"] == catalog["catalogVersion"]:
            assert status["featured"]["ids"] == featured, "Public and managed rotations differ"
        code, reviews, _ = request("/api/discovery/reviews", authenticated=True)
        assert code == 200 and isinstance(reviews["items"], list), "Owner review list unavailable"
        code, error, _ = request("/api/discovery/featured", {"pins": [], "revision": 0}, True, args.url)
        assert code == 400 and error["error"]["code"] == "invalid_featured"
        code, metrics, _ = request("/api/discovery/traffic?days=7", authenticated=True)
        assert code == 200 and len(metrics["daily"]) == 7, "Owner traffic unavailable"
        code, locations, headers = request("/api/discovery/registrations", authenticated=True)
        assert code == 200 and "no-store" in headers.get("Cache-Control", "")
        assert set(locations) == {"total", "unrecorded", "countries", "starCheck"}
        assert set(locations["starCheck"]) == {"state", "checkedAt"}
        assert all(set(row) == {"country", "count", "github", "backfilled", "linked", "starred"}
                   and 0 <= row["linked"] <= row["count"]
                   and (row["starred"] is None or 0 <= row["starred"] <= row["linked"])
                   and 0 <= row["github"] <= row["count"] and 0 <= row["backfilled"] <= row["count"]
                   for row in locations["countries"])
        assert locations["total"] == locations["unrecorded"] + sum(row["count"] for row in locations["countries"])
        accounts = metrics["accounts"]
        assert set(accounts) == {"members", "registrations", "undated", "stars", "starredMembers", "githubLinked"}
        assert all(type(value) is int and value >= 0 for value in accounts.values())
        assert accounts["starredMembers"] <= accounts["members"] and accounts["githubLinked"] <= accounts["members"]
        assert not accounts["stars"] or accounts["starredMembers"] > 0
        assert metrics["totals"]["engaged"] <= metrics["totals"]["visitors"]
        assert all(metrics[key].endswith("+08:00") for key in ("hourlyStartedAt", "accountStartedAt", "returnStartedAt", "asOf"))
        hours = metrics["hourly"]
        assert 0 < len(hours) <= 7 * 24
        assert len({(row["date"], row["hour"]) for row in hours}) == len(hours)
        stock = {"members", "stars", "starredMembers", "githubLinked"}
        allowed = stock | {"returning", "trackedVisitors", "date", "hour", "registrations", "newStars", "visitors", "engaged",
                           "views", "projects", "downloads", "repositories"}
        assert all(set(row) <= allowed and 0 <= row["hour"] < 24
                   and 0 <= row.get("engaged", 0) <= row.get("visitors", 0) for row in hours)
        for row in [metrics["totals"], *metrics["daily"], *hours]:
            assert 0 <= row.get("returning", 0) <= row.get("trackedVisitors", 0) <= row.get("visitors", 0)
        assert all(key in metrics["totals"] and key in hours[-1] for key in ("returning", "trackedVisitors"))
        assert metrics["totals"]["newStars"] == sum(row.get("newStars", 0) for row in hours)
        assert metrics["totals"]["newStars"] == sum(row["newStars"] or 0 for row in metrics["daily"])
        assert all(hours[-1][key] == metrics["daily"][-1]["closing"][key] == accounts[key] for key in stock)
        assert metrics["audienceStartedAt"] and set(metrics["audience"]) - {"engine"} == {"region", "device", "browser"}
        for rows in metrics["audience"].values():
            assert all(set(row) == {"label", "visitors", "engaged", "views"}
                       and 0 <= row["engaged"] <= row["visitors"] for row in rows)
            assert sum(row["views"] for row in rows) <= metrics["totals"]["views"]
        code, candidates, _ = request("/api/discovery/candidates", authenticated=True)
        assert code == 200 and isinstance(candidates.get("items"), list), "Owner candidate access failed"
        code, error, _ = request("/api/discovery/settings", {"threshold": 101}, True, args.url)
        assert code == 400 and error["error"].get("field") == "threshold", "Expected a concrete threshold error"
        assert "100" in error["error"]["message"] and error["error"].get("action"), "Missing corrective guidance"
        code, error, _ = request("/api/discovery/settings", {"threshold": 70}, True, "https://untrusted.invalid")
        assert code == 403 and error["error"]["code"] == "external_origin", "Foreign Origin must remain blocked"
        print("Owner access:", len(candidates["items"]), "candidates; invalid input and foreign Origin rejected.")

    if args.collect:
        assert credentials, "Collection requires the owner's private credential file"
        key = str(uuid.uuid4())
        payload = {"repositories": [args.collect]}
        code, first, _ = request("/api/discovery/run", payload, True, args.url, key)
        assert code in (200, 202), "Collection was not accepted"
        code, second, _ = request("/api/discovery/run", payload, True, args.url, key)
        assert code in (200, 202) and first["job"]["id"] == second["job"]["id"], "Repeated request created another job"
        job_id = first["job"]["id"]
        print("Real collection accepted once:", job_id, flush=True)
        deadline = time.monotonic() + 110
        while time.monotonic() < deadline:
            code, result, _ = request("/api/discovery/jobs/" + job_id, authenticated=True)
            assert code == 200
            job = result["job"]
            if job["state"] not in ("queued", "running"):
                print("Real collection:", job["state"], json.dumps(job["counts"], ensure_ascii=False), flush=True)
                assert job["state"] == "completed" and not job["errors"], "Real GitHub collection did not complete"
                break
            time.sleep(2)
        else:
            raise RuntimeError("Collection is still running; inspect its saved job before retrying")
        code, updated, _ = request("/api/catalog")
        assert code == 200 and len(updated["projects"]) >= project_count
        print("Catalog after collection:", len(updated["projects"]), "projects /",
              sum(len(p["media"]) for p in updated["projects"]), "media")


if __name__ == "__main__":
    main()
