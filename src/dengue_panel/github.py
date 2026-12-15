"""Private GitHub release transport. The token never travels to the asset CDN."""

from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

from . import storage
from .manifest import Asset, FeedError, Release, check, digest, json_bytes, read_json

PANEL_REPO = "Goberlab/dengue-panel"
ARCHIVE_REPO = "Goberlab/dengue-data-archive"
FEED_URL = "github://" + PANEL_REPO
_API = "api.github.com"
_UPLOAD = "uploads.github.com"


class AccessDenied(FeedError):
    """The worker or reader has no access to a private GitHub resource."""

    def __init__(self, repo: str, status: int):
        self.repo = repo
        self.status = status
        super().__init__(f"GitHub {repo} returned HTTP {status}. Check access and rate limits.")


def token() -> str:
    for name in ("DENGUE_PANEL_TOKEN", "GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(name)
        if value:
            return value.strip()
    try:
        p = subprocess.run(
            ["gh", "auth", "token", "--hostname", "github.com"],
            capture_output=True,
            timeout=15,
            check=True,
            text=True,
        )
        if p.stdout.strip():
            return p.stdout.strip()
    except (subprocess.SubprocessError, OSError):
        pass
    raise FeedError("Sign in with gh auth login or set DENGUE_PANEL_TOKEN for the private feed")


class GitHub:
    def __init__(self, repo: str = PANEL_REPO, credential: str | None = None):
        check(repo in (PANEL_REPO, ARCHIVE_REPO), "Unknown repository")
        self.repo = repo
        self._credential = credential or token()

    @contextmanager
    def _response(self, method: str, route: str, *, data=None, binary=False, upload=False):
        check(method == "GET" or self.repo == PANEL_REPO, "The archive is read-only")
        host = _UPLOAD if upload else _API
        path = f"/repos/{self.repo}/{route}".rstrip("/")
        headers = {
            "User-Agent": "Goberlab-dengue-panel",
            "Accept": "application/octet-stream" if binary else "application/vnd.github+json",
            "Authorization": "Bearer " + self._credential,
        }
        if upload:
            headers["Content-Type"] = "application/octet-stream"
            headers["Content-Length"] = str(
                len(data) if isinstance(data, bytes) else os.fstat(data.fileno()).st_size
            )
        elif data is not None:
            data = json_bytes(data)
            headers["Content-Type"] = "application/json"
        connection = http.client.HTTPSConnection(host, timeout=90)
        try:
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            if binary and response.status in (301, 302, 303, 307, 308):
                location = urlsplit(response.getheader("Location") or "")
                check(
                    location.scheme == "https"
                    and location.hostname
                    in {
                        "release-assets.githubusercontent.com",
                        "objects.githubusercontent.com",
                        "github-releases.githubusercontent.com",
                    }
                    and location.port in (None, 443)
                    and not location.username
                    and not location.password,
                    "Unexpected release asset host",
                )
                connection.close()
                connection = http.client.HTTPSConnection(location.hostname, timeout=90)
                connection.request(
                    "GET",
                    location.path + ("?" + location.query if location.query else ""),
                    headers={"User-Agent": "Goberlab-dengue-panel"},
                )
                response = connection.getresponse()
            yield response
        except http.client.HTTPException as exc:
            raise FeedError("Incomplete GitHub response. Retry the same pin.") from exc
        finally:
            connection.close()

    def api(self, route: str, *, method: str = "GET", data=None, missing=False, upload=False):
        with self._response(method, route, data=data, upload=upload) as response:
            if response.status == 404 and missing:
                return None
            if response.status in (401, 403, 404):
                raise AccessDenied(self.repo, response.status)
            check(
                response.status in (200, 201, 204),
                f"GitHub {self.repo} returned HTTP {response.status}. Check repository access and rate limits.",
            )
            if response.status == 204:
                return None
            try:
                return json.load(response)
            except ValueError as exc:
                raise FeedError("Invalid GitHub API response") from exc

    def verify_private(self):
        repo = self.api("")
        check(
            repo["private"] is True and repo["full_name"].lower() == self.repo.lower(),
            "Expected the private repository. Stopping transfer.",
        )

    @contextmanager
    def download(self, asset_id: int):
        check(type(asset_id) is int and asset_id > 0, "Invalid GitHub asset ID")
        with self._response("GET", f"releases/assets/{asset_id}", binary=True) as response:
            if response.status in (401, 403, 404):
                raise AccessDenied(self.repo, response.status)
            check(
                response.status == 200,
                f"Download failed for asset {asset_id} (HTTP {response.status})",
            )
            yield response

    def upload(self, release_id: int, name: str, data):
        response = self.api(
            f"releases/{release_id}/assets?name={quote(name, safe='')}",
            method="POST",
            data=data,
            upload=True,
        )
        check(
            response["state"] == "uploaded" and response["name"] == name, "Incomplete asset upload"
        )
        return response


def _releases(api):
    page = 1
    while True:
        rows = api.api(f"releases?per_page=100&page={page}")
        yield from rows
        if len(rows) < 100:
            return
        page += 1


class GitHubFeed:
    """Resolve each pin by tag. Asset IDs are locators, never a substitute for a hash."""

    def __init__(self, api: GitHub | None = None):
        self.api = api or GitHub()
        self.api.verify_private()
        self._latest = None
        self._locations = {}

    def head(self, *, optional=False):
        self._latest = self.api.api("releases/latest", missing=True)
        if self._latest and not self._latest["tag_name"].startswith("panel-"):
            # Kits and checkpoints are usually prereleases. A repository-wide
            # latest designation on one of them must not hide the panel.
            self._latest = max(
                (
                    r
                    for r in _releases(self.api)
                    if not r["draft"]
                    and not r["prerelease"]
                    and re.fullmatch("panel-[a-f0-9]{64}", r["tag_name"])
                ),
                key=lambda r: (r.get("published_at") or "", r["id"]),
                default=None,
            )
        if self._latest is None and optional:
            return None
        check(self._latest is not None, "The private feed has no published releases")
        tag = self._latest["tag_name"]
        check(tag.startswith("panel-"), "Unexpected tag on distribution repository")
        return digest(tag[6:])

    def read(self, pin):
        tag = "panel-" + digest(pin)
        info = self._latest
        if info is None or tag != info["tag_name"]:
            info = self.api.api(f"releases/tags/{tag}")
        check(
            not info["draft"] and not info["prerelease"] and info["tag_name"] == tag,
            "Unpublished or mismatched release",
        )
        matches = [a for a in info["assets"] if a["name"] == "manifest.json"]
        check(len(matches) == 1, "Expected one published manifest")
        with self.api.download(matches[0]["id"]) as stream:
            raw = stream.read(8 * 1024 * 1024 + 1)
        check(len(raw) <= 8 * 1024 * 1024, "Oversized delivery manifest")
        obj = read_json(raw)
        check(
            set(obj) == {"release", "objects"}
            and isinstance(obj["release"], dict)
            and isinstance(obj["objects"], dict),
            "Invalid remote manifest",
        )
        release = Release.decode(json_bytes(obj["release"]), pin)
        locations = obj["objects"]
        check(
            set(locations) == {a.sha256 for a in release.assets}
            and all(type(i) is int and i > 0 for i in locations.values()),
            "Invalid asset list",
        )
        self._locations[pin] = locations
        return release

    def install(self, root: Path, pin: str, asset: Asset):
        asset_id = self._locations[pin][asset.sha256]
        return storage.install_from(root, lambda: self.api.download(asset_id), asset)


def _matches(github, asset_id, sha256):
    with github.download(asset_id) as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == sha256


def _put(github: GitHub, draft: dict, name: str, data: bytes | Path, sha256: str) -> int:
    """Retry only inside our unpublished draft. Never replace a published asset."""
    check(draft["draft"], "Refusing to edit a published release")
    for remote in draft["assets"]:
        if remote["name"] != name:
            continue
        if remote["state"] == "uploaded" and _matches(github, remote["id"], sha256):
            return remote["id"]
        if remote["state"] in ("starter", "uploaded"):
            current = github.api(f"releases/{draft['id']}")
            check(
                current["draft"] and current["tag_name"] == draft["tag_name"],
                "Draft changed during upload recovery",
            )
            github.api(f"releases/assets/{remote['id']}", method="DELETE")
            break
        raise FeedError("Unknown draft asset state")
    if isinstance(data, bytes):
        uploaded = github.upload(draft["id"], name, data)
    else:
        with data.open("rb") as stream:
            uploaded = github.upload(draft["id"], name, stream)
    if uploaded.get("digest"):
        check(
            uploaded["digest"] == "sha256:" + sha256, "GitHub asset digest differs from local bytes"
        )
    else:
        with github.download(uploaded["id"]) as stream:
            check(
                hashlib.file_digest(stream, "sha256").hexdigest() == sha256,
                "Remote checksum mismatch",
            )
    return uploaded["id"]


def distribute(root: Path, pin: str, *, api: GitHub | None = None) -> str:
    """Publish one verified child of the current pin. Retry an existing draft safely."""
    from .validation import validate_frames

    local = Release.read(root, pin)
    for a in local.assets:
        storage.verify(a.path(root), a.sha256, a.size)
    validate_frames(local, root, distribution=True)
    remote = GitHubFeed(api)
    github = remote.api
    latest = remote.head(optional=True)
    if latest == pin:
        remote.read(pin)
        return pin
    check(
        latest == local.previous, "Publish in order. This release does not follow the remote head."
    )
    if latest:
        remote.read(latest)
    old = remote._locations.get(latest, {})
    tag = "panel-" + pin
    check(len(local.assets) < 1000, "Release must have fewer than 1000 assets")
    # List drafts using the publisher's credentials. Consumers resolve published tags only.
    drafts = [r for r in _releases(github) if r["tag_name"] == tag]
    check(len(drafts) <= 1, "Conflicting release drafts")
    if drafts:
        draft = drafts[0]
        check(draft["draft"], "This pin was published but is no longer the head")
    else:
        approved = []
        if local.training_mode:
            approved.append("training (" + local.training_mode + ")")
        if local.forecast_ready:
            approved.append("forecast inputs subject to expiry")
        scope = ", ".join(approved) or "inspection only"
        draft = github.api(
            "releases",
            method="POST",
            data={
                "name": f"{local.issue_week} pilot · {scope} · {pin[:12]}",
                "tag_name": tag,
                "draft": True,
                "prerelease": False,
                "body": f"Delivery pin `{pin}`\n\nUse the [pipeline client](https://github.com/Goberlab/dengue-data-pipeline#read-the-panel) to verify assets and job readiness.",
            },
        )
    locations = {}
    for asset in local.assets:
        sha = asset.sha256
        if sha not in locations:
            if sha in old:
                check(
                    _matches(github, old[sha], sha), "Remote asset no longer matches prior release"
                )
                locations[sha] = old[sha]
            else:
                locations[sha] = _put(github, draft, sha + ".parquet", asset.path(root), sha)
    wrapper = json_bytes({"release": read_json(local.encoded), "objects": locations})
    _put(github, draft, "manifest.json", wrapper, hashlib.sha256(wrapper).hexdigest())
    check(remote.head(optional=True) == latest, "Remote head changed during publication")
    github.api(
        f"releases/{draft['id']}", method="PATCH", data={"draft": False, "make_latest": "true"}
    )
    check(remote.read(pin).pin == pin, "Unable to re-read published release")
    return pin
