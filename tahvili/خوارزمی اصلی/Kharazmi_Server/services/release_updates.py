"""Read trusted release metadata and verify downloads without exposing server credentials."""
import hashlib
import json
import logging
import os
import re
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import requests
from fastapi import APIRouter, HTTPException

REPO = "eternity-lord/KharazmiFinal"
RELEASES = f"https://api.github.com/repos/{REPO}/releases?per_page=20"
ASSET_ROOT = f"https://github.com/{REPO}/releases/download/"
HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
CHANNELS = {"original", "redesign"}
MAX_ASSET = 180 * 1024 * 1024
log = logging.getLogger(__name__)
router = APIRouter()


def version_tuple(value: str) -> tuple[int, ...]:
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9]\d{0,5})(?:\.(?:0|[1-9]\d{0,5})){2}", value, re.ASCII):
        raise ValueError("Invalid version")
    return tuple(map(int, value.split(".")))


@dataclass(frozen=True)
class Asset:
    version: str
    url: str
    sha256: str
    size: int


@dataclass(frozen=True)
class AndroidUpdate(Asset):
    versionCode: int


def release_asset(release: dict, name: str, limit: int = MAX_ASSET) -> Asset | None:
    for row in release.get("assets", []):
        if row.get("name") != name:
            continue
        size, digest, url = row.get("size"), row.get("digest"), row.get("browser_download_url")
        expected = f"{ASSET_ROOT}{release['tag_name']}/{name}"
        if (row.get("state") == "uploaded" and type(size) is int and 0 < size <= limit and
                isinstance(digest, str) and re.fullmatch(r"sha256:[0-9a-f]{64}", digest) and url == expected):
            return Asset(release["tag_name"][1:], expected, digest[7:], size)
    return None


def _session() -> requests.Session:
    session = requests.Session()
    session.trust_env = False
    return session


def _write_verified(http: requests.Session, asset: Asset, output) -> None:
    url = asset.url
    deadline = time.monotonic() + (25 if asset.size <= 4096 else 300)
    for _ in range(4):
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc not in HOSTS:
            raise ValueError("Untrusted download redirect")
        with http.get(url, timeout=(5, 20), allow_redirects=False, stream=True) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers["Location"])
                continue
            response.raise_for_status()
            digest, size = hashlib.sha256(), 0
            for block in response.iter_content(64 * 1024):
                size += len(block)
                if time.monotonic() > deadline or size > asset.size:
                    raise ValueError("Unexpected download size")
                digest.update(block)
                output.write(block)
            if size != asset.size or digest.hexdigest() != asset.sha256:
                raise ValueError("Download integrity check failed")
            return
    raise ValueError("Too many redirects")


def _published(http: requests.Session) -> list[dict]:
    with http.get(RELEASES, headers={"Accept": "application/vnd.github+json"}, timeout=(4, 8),
                  allow_redirects=False, stream=True) as response:
        if response.status_code != 200:
            raise ValueError("Release catalog unavailable")
        payload = bytearray()
        for block in response.iter_content(64 * 1024):
            payload.extend(block)
            if len(payload) > 2 * 1024 * 1024:
                raise ValueError("Release catalog too large")
    releases = []
    for row in json.loads(payload):
        tag = row.get("tag_name", "")
        if row.get("draft") is not False or row.get("prerelease") is not False or not tag.startswith("v"):
            continue
        try:
            order = version_tuple(tag[1:])
        except ValueError:
            continue
        releases.append((order, row))
    return [row for _, row in sorted(releases, key=lambda pair: pair[0], reverse=True)]


def android_releases(http: requests.Session) -> dict[str, AndroidUpdate]:
    from io import BytesIO

    updates: dict[str, AndroidUpdate] = {}
    for row in _published(http):
        manifest = release_asset(row, "kharazmi-update.json", 4096)
        if manifest is None:
            continue
        assets = {}
        for channel in CHANNELS - updates.keys():
            prefix = "Kharazmi" if channel == "original" else "Kharazmi-Redesign"
            apk = release_asset(row, f"{prefix}-{manifest.version}.apk")
            if apk is not None:
                assets[channel] = apk
        if not assets:
            continue
        output = BytesIO()
        _write_verified(http, manifest, output)
        data = json.loads(output.getvalue())
        if data.get("schema") != 1 or data.get("version") != manifest.version:
            raise ValueError("Invalid update manifest")
        for channel, apk in assets.items():
            code = data.get("android", {}).get(channel)
            if type(code) is int and 0 < code <= 2_100_000_000:
                updates[channel] = AndroidUpdate(**asdict(apk), versionCode=code)
        if updates.keys() >= CHANNELS:
            break
    return updates


_cache: dict[str, AndroidUpdate] = {}
_refresh_at = 0.0
_lock = threading.Lock()


def refresh_if_due() -> None:
    global _refresh_at
    if os.environ.get("KHARAZMI_UPDATES_ENABLED") != "1" or not _lock.acquire(blocking=False):
        return
    try:
        if time.monotonic() < _refresh_at:
            return
        try:
            with _session() as http:
                refreshed = android_releases(http)
            # A transient catalog/publishing issue cannot unlock clients already notified.
            for key, entry in refreshed.items():
                if key not in _cache or entry.versionCode >= _cache[key].versionCode:
                    _cache[key] = entry
            _refresh_at = time.monotonic() + UPDATE_INTERVAL_SECONDS
        except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
            _refresh_at = time.monotonic() + UPDATE_INTERVAL_SECONDS
            log.warning("Release catalog refresh failed")
    finally:
        _lock.release()


UPDATE_INTERVAL_SECONDS = 15 * 60


def poll_catalog(stop: threading.Event) -> None:
    """Refresh independently of client requests, without delaying startup."""
    while not stop.is_set():
        refresh_if_due()
        stop.wait(UPDATE_INTERVAL_SECONDS)


@router.get("/updates/status")
def update_status(channel: str = "original"):
    from server_version import VERSION

    if channel not in CHANNELS:
        raise HTTPException(400, "Unknown update channel")
    if os.environ.get("KHARAZMI_UPDATES_ENABLED") != "1":
        return {"serverVersion": VERSION, "android": None}
    return {"serverVersion": VERSION, "android": _cache.get(channel)}


def windows_release(http: requests.Session, installed: str, channel: str) -> Asset | None:
    name = "KharazmiServer-Update.exe" if channel == "original" else "KharazmiServer-Redesign-Update.exe"
    for row in _published(http):
        if version_tuple(row["tag_name"][1:]) <= version_tuple(installed):
            break
        asset = release_asset(row, name)
        if asset:
            return asset
    return None


def updater_cli(args) -> int:
    from server_version import CHANNEL, VERSION

    with _session() as http:
        candidate = windows_release(http, VERSION, CHANNEL)
        if args.command == "check-update":
            print(json.dumps(asdict(candidate) if candidate else None), flush=True)
            return 0
        if candidate is None or candidate.version != args.update_version:
            raise ValueError("Release changed; check again before installation")
        # The installer creates this private root (SYSTEM + Administrators only).
        # The elevated companion validates the root and creates a fresh staging directory.
        staging = Path(args.data_dir)
        with (staging / "server-update.exe").open("xb") as output:
            _write_verified(http, candidate, output)
        return 0
