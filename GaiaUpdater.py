from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import re
import tempfile
import threading
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen


ROOT_DIR = Path(__file__).resolve().parent
GITHUB_REPOSITORY = "JonesthemBones/Project-Gaia"
LATEST_RELEASE_URL = (
    "https://api.github.com/repos/{}/releases/latest".format(GITHUB_REPOSITORY)
)
VERSION_FILE = ROOT_DIR / "VERSION"
UPDATE_FILE_PATHS = (
    "LICENSE",
    "README.md",
    "VERSION",
    "GaiaUpdater.py",
    "Start Gaia.bat",
    "App/Backend/Gaia.py",
    "App/Interactions/app.js",
    "App/Interactions/markdown.js",
    "App/Pages/index.html",
    "App/Styling/style.css",
)
UPDATE_TIMEOUT_SECONDS = 30
MAX_API_RESPONSE_BYTES = 1_000_000
MAX_ARCHIVE_BYTES = 50_000_000
UPDATE_LOCK = threading.Lock()
VERSION_PATTERN = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")


class UpdateError(RuntimeError):
    pass


def _read_url(url: str, max_bytes: int) -> bytes:
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Project-Gaia-Updater",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urlopen(request, timeout=UPDATE_TIMEOUT_SECONDS) as response:
            content = response.read(max_bytes + 1)
    except HTTPError as error:
        raise UpdateError(
            "GitHub returned HTTP {} while checking or downloading the release."
            .format(error.code)
        ) from error
    except (URLError, TimeoutError, OSError) as error:
        raise UpdateError(
            "Could not reach GitHub to check or download the release: {}."
            .format(error)
        ) from error
    if len(content) > max_bytes:
        raise UpdateError("The GitHub release response is larger than expected.")
    return content


def _version_parts(version: str) -> tuple[int, int, int]:
    match = VERSION_PATTERN.fullmatch(version)
    if match is None:
        raise UpdateError("Gaia versions must use MAJOR.MINOR.PATCH format.")
    return tuple(int(part) for part in match.groups())


def _local_version() -> str:
    try:
        version = VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise UpdateError("Could not read the installed Gaia version.") from error
    _version_parts(version)
    return version


def _release_info() -> dict:
    try:
        release = json.loads(_read_url(LATEST_RELEASE_URL, MAX_API_RESPONSE_BYTES))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UpdateError("GitHub returned invalid release information.") from error
    if not isinstance(release, dict):
        raise UpdateError("GitHub returned invalid release information.")

    tag_name = release.get("tag_name")
    if not isinstance(tag_name, str) or not tag_name.startswith("v"):
        raise UpdateError("The latest GitHub release has an invalid version tag.")
    version = tag_name[1:]
    _version_parts(version)
    if release.get("draft") or release.get("prerelease"):
        raise UpdateError("The latest GitHub release is not a stable release.")

    expected_names = {
        "Gaia-v{}.zip".format(version),
        "Gaia-v{}.zip.sha256".format(version),
    }
    assets = release.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("The latest GitHub release has no downloadable assets.")
    asset_urls = {}
    for asset in assets:
        if not isinstance(asset, dict) or asset.get("name") not in expected_names:
            continue
        name = asset["name"]
        download_url = asset.get("browser_download_url")
        parsed_url = urlsplit(download_url) if isinstance(download_url, str) else None
        if (
            name in asset_urls
            or parsed_url is None
            or parsed_url.scheme != "https"
            or parsed_url.hostname != "github.com"
        ):
            raise UpdateError("The latest GitHub release has invalid download assets.")
        asset_urls[name] = download_url
    if set(asset_urls) != expected_names:
        raise UpdateError(
            "The latest GitHub release is missing its ZIP or SHA-256 checksum."
        )

    return {
        "version": version,
        "release_url": release.get("html_url", ""),
        "archive_name": "Gaia-v{}.zip".format(version),
        "archive_url": asset_urls["Gaia-v{}.zip".format(version)],
        "checksum_url": asset_urls["Gaia-v{}.zip.sha256".format(version)],
    }


def _check_for_updates() -> dict:
    local_version = _local_version()
    release = _release_info()
    available = _version_parts(release["version"]) > _version_parts(local_version)
    return {
        "available": available,
        "latest_version": release["version"],
        "release_url": release["release_url"],
        "files": list(UPDATE_FILE_PATHS) if available else [],
    }


def check_for_updates() -> dict:
    with UPDATE_LOCK:
        return _check_for_updates()


def _download_release_files(release: dict) -> dict[str, bytes]:
    archive_name = release["archive_name"]
    archive_bytes = _read_url(release["archive_url"], MAX_ARCHIVE_BYTES)
    checksum_bytes = _read_url(release["checksum_url"], 256)
    try:
        checksum = checksum_bytes.decode("ascii").strip().split()
    except UnicodeDecodeError as error:
        raise UpdateError("The GitHub release checksum is invalid.") from error
    if (
        len(checksum) != 2
        or checksum[0] != hashlib.sha256(archive_bytes).hexdigest()
        or checksum[1] != archive_name
    ):
        raise UpdateError("The GitHub release ZIP failed its SHA-256 checksum.")

    archive_root = "Project-Gaia-{}".format(release["version"])
    expected_members = {
        "{}/{}".format(archive_root, relative_path): relative_path
        for relative_path in UPDATE_FILE_PATHS
    }
    try:
        with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
            members = archive.infolist()
            names = [member.filename for member in members]
            if len(names) != len(set(names)) or set(names) != set(expected_members):
                raise UpdateError(
                    "The GitHub release ZIP does not contain the expected Gaia files."
                )
            if sum(member.file_size for member in members) > MAX_ARCHIVE_BYTES:
                raise UpdateError("The GitHub release ZIP expands beyond the allowed size.")
            files = {
                relative_path: archive.read(member_name)
                for member_name, relative_path in expected_members.items()
            }
    except UpdateError:
        raise
    except (OSError, RuntimeError, zipfile.BadZipFile, zipfile.LargeZipFile) as error:
        raise UpdateError("The GitHub release ZIP could not be read.") from error

    try:
        archived_version = files["VERSION"].decode("utf-8").strip()
    except UnicodeDecodeError as error:
        raise UpdateError("The GitHub release ZIP has an invalid VERSION file.") from error
    if archived_version != release["version"]:
        raise UpdateError("The GitHub release ZIP version does not match its tag.")
    return files


def _local_path(relative_path: str) -> Path:
    root = ROOT_DIR.resolve()
    path = root.joinpath(*relative_path.split("/"))
    try:
        path.resolve().relative_to(root)
    except ValueError as error:
        raise UpdateError(
            "Update path resolves outside the Gaia folder: {}.".format(relative_path)
        ) from error
    return path


def _backup_app_files() -> str:
    timestamp = datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y%m%dT%H%M%S%fZ"
    )
    backup_relative = "Data/updates/backups/{}".format(timestamp)
    backup_root = _local_path(backup_relative)
    try:
        for relative_path in UPDATE_FILE_PATHS:
            target = _local_path(relative_path)
            if not target.is_file():
                continue
            backup_path = backup_root.joinpath(*relative_path.split("/"))
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            backup_path.write_bytes(target.read_bytes())
    except OSError as error:
        raise UpdateError("Could not create update backups: {}".format(error)) from error
    return backup_relative


def _install_files(files: dict[str, bytes], backup_relative: str) -> None:
    installed = []
    try:
        for relative_path in UPDATE_FILE_PATHS:
            target = _local_path(relative_path)
            target.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary_name = tempfile.mkstemp(
                prefix=".gaia-update-", dir=str(target.parent)
            )
            try:
                with os.fdopen(descriptor, "wb") as temporary_file:
                    temporary_file.write(files[relative_path])
                    temporary_file.flush()
                    os.fsync(temporary_file.fileno())
                os.replace(temporary_name, str(target))
                installed.append(relative_path)
            finally:
                if os.path.exists(temporary_name):
                    os.unlink(temporary_name)
    except OSError as error:
        rollback_errors = []
        backup_root = _local_path(backup_relative)
        for relative_path in reversed(installed):
            target = _local_path(relative_path)
            backup = backup_root.joinpath(*relative_path.split("/"))
            try:
                if backup.is_file():
                    target.write_bytes(backup.read_bytes())
                elif target.exists():
                    target.unlink()
            except OSError as rollback_error:
                rollback_errors.append(str(rollback_error))
        rollback_message = (
            " The rollback was incomplete: {}.".format("; ".join(rollback_errors))
            if rollback_errors
            else ""
        )
        raise UpdateError(
            "Could not install the GitHub release. Previous app files are backed up "
            "at {}: {}.{}".format(backup_relative, error, rollback_message)
        ) from error


def apply_update() -> dict:
    with UPDATE_LOCK:
        local_version = _local_version()
        release = _release_info()
        if _version_parts(release["version"]) <= _version_parts(local_version):
            return {
                "updated": False,
                "latest_version": release["version"],
                "files": [],
                "backup_path": None,
            }

        files = _download_release_files(release)
        backup_relative = _backup_app_files()
        _install_files(files, backup_relative)

    return {
        "updated": True,
        "latest_version": release["version"],
        "files": list(UPDATE_FILE_PATHS),
        "backup_path": backup_relative,
    }
