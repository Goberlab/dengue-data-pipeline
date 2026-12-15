"""Exercise the same release protocol without credentials or live network calls."""

import hashlib
import io
import json
from contextlib import contextmanager

import pytest

from dengue_panel import FeedError, follow, sync
from dengue_panel.github import FEED_URL, GitHub, distribute
from dengue_panel.publisher import publish


class Releases:
    """Only the private release endpoints used by the client and writer."""

    def __init__(self):
        self.releases = []
        self.data = {}
        self.downloads = []
        self.fail_once = None
        self.private = True

    def verify_private(self):
        if not self.private:
            raise FeedError("not private")

    @contextmanager
    def download(self, asset_id):
        self.downloads.append(asset_id)
        yield io.BytesIO(self.data[asset_id])

    def api(self, route, *, method="GET", data=None, missing=False):
        if method == "POST":
            release = {**data, "assets": [], "id": len(self.releases) + 1}
            self.releases.append(release)
            return release
        if method == "PATCH":
            item = self.releases[-1]
            assert item["assets"][-1]["name"] == "manifest.json"
            item.update(data)
            return item
        if route == "releases/latest":
            return next((r for r in self.releases[::-1] if not r["draft"]), None)
        if route.startswith("releases/tags/"):
            return next(r for r in self.releases if r["tag_name"] == route.split("/")[-1])
        assert route.startswith("releases?")
        return self.releases

    def upload(self, release_id, name, data):
        if name == self.fail_once:
            self.fail_once = None
            raise FeedError("interrupted upload")
        value = data if isinstance(data, bytes) else data.read()
        num = len(self.data) + 1
        self.data[num] = value
        entry = {
            "name": name,
            "id": num,
            "state": "uploaded",
            "size": len(value),
            "digest": "sha256:" + hashlib.sha256(value).hexdigest(),
        }
        self.releases[release_id - 1]["assets"].append(entry)
        return entry


@pytest.fixture
def github(monkeypatch):
    repo = Releases()
    monkeypatch.setattr("dengue_panel.github.GitHub", lambda: repo)
    return repo


def test_remote_pins_changes_and_offline_reads(github, stage, monkeypatch):
    first = publish(stage())
    distribute(first.root, first.pin)
    monkeypatch.delenv("DENGUE_FEED")
    a = sync()
    assert a.pin == first.pin and a.files_copied == 2
    changed = publish(stage(2), feed=first.root)
    distribute(changed.root, changed.pin)
    assert len(github.data) == 5  # two manifests and three distinct data files
    assert len(github.releases) == 2
    assert sync().files_copied == 1
    assert next(follow(after=a.pin)).pin == changed.pin
    assert not sync(pin=a.pin).changed
    github.private = False
    with pytest.raises(FeedError):
        sync()
    assert sync(offline=True, pin=first.pin).pin == first.pin
    assert sync(offline=True).pin == changed.pin


def test_draft_recovery_and_idempotence(github, stage):
    a = publish(stage())
    distribute(a.root, a.pin)
    b = publish(stage(2))
    github.fail_once = "manifest.json"
    with pytest.raises(FeedError, match="interrupted"):
        distribute(b.root, b.pin)
    assert sync(FEED_URL).pin == a.pin
    distribute(b.root, b.pin)
    distribute(b.root, b.pin)
    assert sync(FEED_URL).pin == b.pin
    assert len(github.releases) == 2
    assert len(github.data) == 5


def test_forged_locator_cannot_change_cached_release(github, stage):
    a = publish(stage())
    distribute(a.root, a.pin)
    sync(FEED_URL)
    b = publish(stage(2))
    distribute(b.root, b.pin)
    manifest_id = github.releases[-1]["assets"][-1]["id"]
    metadata = json.loads(github.data[manifest_id])
    metadata["objects"] = {sha: 1 for sha in metadata["objects"]}
    github.data[manifest_id] = json.dumps(metadata).encode()
    with pytest.raises(FeedError, match="length|checksum"):
        sync(FEED_URL)
    assert sync(offline=True).pin == a.pin


def test_release_cannot_skip_its_parent(github, stage):
    publish(stage())
    second = publish(stage(2))
    with pytest.raises(FeedError, match="in order"):
        distribute(second.root, second.pin)
    assert github.releases == []


def test_remotes_are_explicit(stage):
    with pytest.raises(FeedError, match="local"):
        publish(stage(), feed=FEED_URL)
    with pytest.raises(FeedError):
        sync("github://another-owner/not-the-panel")


def test_cdn_never_receives_authorization(monkeypatch):
    calls = []

    class Connection:
        def __init__(self, host, timeout):
            self.host = host

        def request(self, method, path, **kwargs):
            calls.append((self.host, kwargs["headers"]))

        def getresponse(self):
            return self

        def getheader(self, name):
            return "https://release-assets.githubusercontent.com/object?sig=example"

        def close(self):
            pass

        @property
        def status(self):
            return 302 if self.host == "api.github.com" else 200

    monkeypatch.setattr("http.client.HTTPSConnection", Connection)
    with GitHub(credential="synthetic").download(7):
        pass
    assert "Authorization" in calls[0][1] and "Authorization" not in calls[1][1]
    monkeypatch.setattr(Connection, "getheader", lambda *_: "https://example.com/untrusted")
    with pytest.raises(FeedError, match="host"), GitHub(credential="synthetic").download(7):
        pass
