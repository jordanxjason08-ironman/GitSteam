"""Check the deployed boundary; credentials stay in a local 0600 config file."""
import argparse
import base64
import json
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
    if credentials:
        owner = urlsplit(credentials["url"])
        if (base.scheme, base.hostname, base.port) != (owner.scheme, owner.hostname, owner.port):
            parser.error("Credentials belong to another origin. Check --url and --credentials-file.")

    def request(path, data=None, authenticated=False, origin=None, key=None):
        headers = {"Accept": "application/json"}
        if authenticated:
            if not credentials:
                raise ValueError("A private credential file is required")
            raw = (credentials["username"] + ":" + credentials["password"]).encode()
            headers["Authorization"] = "Basic " + base64.b64encode(raw).decode()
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
    media_count = sum(len(p["media"]) for p in catalog["projects"])
    code, public, _ = request("/api/discovery/status")
    assert code == 200 and set(public) == {"catalogVersion"}, "Public polling must only expose catalogVersion"
    for path, data in [("/manage", None), ("/api/discovery/traffic", None), ("/api/discovery/management", None), ("/api/discovery/candidates", None),
                       ("/api/discovery/run", {"repositories": ["flowith-ai/vibe-puppet"]}),
                       ("/api/discovery/settings", {"threshold": 0})]:
        code, _, headers = request(path, data)
        assert code == 401 and headers.get("WWW-Authenticate"), path + " must require login"
    code, account, headers = request("/api/account/session")
    assert code == 200 and account in ({"user": None, "favorites": []},
                                       {"user": None, "favorites": [], "githubEnabled": True}), "Guest session must not contain member data"
    assert "no-store" in headers.get("Cache-Control",""), "Account state must not be cached"
    assert "frame-ancestors 'none'" in headers.get("Content-Security-Policy",""), "Expected framing protection"
    for path in ["/.env", "/.work/discovery.sqlite3", "/.work/accounts.sqlite3", "/.work/traffic.sqlite3", "/backend/httpd.py"]:
        assert request(path)[0] in (403, 404), path + " must not be served"
    print("Public catalog:", project_count, "projects /", media_count, "media; private routes protected.")

    if credentials:
        assert request("/manage", authenticated=True)[0] == 200, "Owner page unavailable"
        code, status, _ = request("/api/discovery/management", authenticated=True)
        assert code == 200 and "settings" in status and "activeJob" in status, "Owner status unavailable"
        code, metrics, _ = request("/api/discovery/traffic?days=7", authenticated=True)
        assert code == 200 and len(metrics["daily"]) == 7, "Owner traffic unavailable"
        assert metrics["totals"]["engaged"] <= metrics["totals"]["visitors"]
        assert metrics["audienceStartedAt"] and set(metrics["audience"]) == {"region", "device", "browser"}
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
