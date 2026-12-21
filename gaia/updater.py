"""GitHub Releases-based updater for Project Gaia source installations."""

import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any, Dict, Optional
from urllib.parse import urlsplit

import httpx


REPOSITORY = "JonesthemBones/Project-Gaia"
RELEASE_API_URL = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
ROOT_DIR = Path(__file__).resolve().parent.parent
VERSION_FILE = ROOT_DIR / "VERSION"
MAX_ARCHIVE_BYTES = 500 * 1024 * 1024
MAX_EXTRACTED_BYTES = 1024 * 1024 * 1024
MAX_ARCHIVE_FILES = 15000
_HEADERS = {
    "Accept": "application/vnd.github+json",
    "User-Agent": "Project-Gaia-Updater",
    "X-GitHub-Api-Version": "2022-11-28",
}


class UpdateError(RuntimeError):
    """Raised when a release cannot be fetched or safely installed."""


def get_current_version() -> str:
    try:
        version = VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise UpdateError(f"Unable to read the installed version: {exc}") from exc
    if not version:
        raise UpdateError("The installed version file is empty.")
    return version


def versions_match(local_version: str, release_tag: str) -> bool:
    return local_version.strip().lstrip("vV") == release_tag.strip().lstrip("vV")


def _validate_release(payload: Any) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise UpdateError("GitHub returned an invalid release response.")

    tag = payload.get("tag_name")
    archive_url = payload.get("zipball_url")
    if not isinstance(tag, str) or not tag.strip():
        raise UpdateError("The latest GitHub release has no tag.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,99}", tag.strip()):
        raise UpdateError("The latest GitHub release has an invalid tag.")
    if not isinstance(archive_url, str):
        raise UpdateError("The latest GitHub release has no source archive.")

    parsed_url = urlsplit(archive_url)
    if (
        parsed_url.scheme != "https"
        or parsed_url.hostname != "api.github.com"
        or not parsed_url.path.startswith(f"/repos/{REPOSITORY}/zipball/")
    ):
        raise UpdateError("GitHub returned an unexpected source archive URL.")

    return {
        "tag_name": tag.strip(),
        "name": str(payload.get("name") or tag).strip(),
        "body": str(payload.get("body") or ""),
        "html_url": str(payload.get("html_url") or f"https://github.com/{REPOSITORY}/releases"),
        "published_at": str(payload.get("published_at") or ""),
        "zipball_url": archive_url,
    }


def fetch_latest_release(client: Optional[httpx.Client] = None) -> Dict[str, Any]:
    try:
        if client is not None:
            response = client.get(RELEASE_API_URL)
            return _release_from_response(response)
        with httpx.Client(headers=_HEADERS, timeout=15, follow_redirects=True) as session:
            response = session.get(RELEASE_API_URL)
            return _release_from_response(response)
    except httpx.RequestError as exc:
        raise UpdateError(f"Could not contact the GitHub Releases API: {exc}") from exc


def _release_from_response(response: httpx.Response) -> Dict[str, Any]:
    if response.status_code == 404:
        raise UpdateError("No published stable GitHub release is available yet.")
    if response.status_code == 403 and response.headers.get("X-RateLimit-Remaining") == "0":
        raise UpdateError("GitHub API rate limit reached. Try again later.")
    if response.is_error:
        raise UpdateError(f"GitHub Releases API returned HTTP {response.status_code}.")
    try:
        payload = response.json()
    except ValueError as exc:
        raise UpdateError("GitHub returned invalid JSON for the latest release.") from exc
    return _validate_release(payload)


def _preserve_from_release(relative_path: Path) -> bool:
    parts = relative_path.parts
    if any(part in (".git", ".venv", "venv", "__pycache__") for part in parts):
        return True
    if any(part == ".env" or part.startswith(".env.") for part in parts):
        return True
    if parts[:2] == ("gaia", "data"):
        return relative_path.suffix.lower() != ".wasm"
    if parts[:2] == ("gaia", "bin") and relative_path.name != ".gitkeep":
        return True
    return parts[:3] == ("gaia", "static", "generated")


def _safe_archive_paths(archive: zipfile.ZipFile):
    members = []
    roots = set()
    total_size = 0
    infos = archive.infolist()
    if len(infos) > MAX_ARCHIVE_FILES:
        raise UpdateError("The release archive contains too many files.")

    for info in infos:
        name = info.filename
        if "\\" in name:
            raise UpdateError("The release archive contains an invalid path.")
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or not path.parts
            or any(part in ("", ".", "..") or ":" in part for part in path.parts)
        ):
            raise UpdateError("The release archive contains an unsafe path.")
        roots.add(path.parts[0])
        if len(path.parts) < 2 or info.is_dir():
            continue
        mode = info.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise UpdateError("The release archive contains a symbolic link.")
        relative = Path(*path.parts[1:])
        if relative.is_absolute() or relative == Path("VERSION") or _preserve_from_release(relative):
            continue
        total_size += info.file_size
        if total_size > MAX_EXTRACTED_BYTES:
            raise UpdateError("The release archive expands beyond the supported size.")
        members.append((info, relative))

    if len(roots) != 1:
        raise UpdateError("The release archive has an unexpected directory layout.")
    if not members:
        raise UpdateError("The release archive contains no installable Project Gaia files.")
    return members


def _download_archive(client: httpx.Client, archive_url: str, destination: Path) -> None:
    try:
        with client.stream("GET", archive_url) as response:
            if response.is_error:
                raise UpdateError(f"GitHub release archive returned HTTP {response.status_code}.")
            length = response.headers.get("Content-Length")
            if length and length.isdigit() and int(length) > MAX_ARCHIVE_BYTES:
                raise UpdateError("The release archive exceeds the supported download size.")
            downloaded = 0
            with destination.open("wb") as output:
                for chunk in response.iter_bytes():
                    downloaded += len(chunk)
                    if downloaded > MAX_ARCHIVE_BYTES:
                        raise UpdateError("The release archive exceeds the supported download size.")
                    output.write(chunk)
    except httpx.RequestError as exc:
        raise UpdateError(f"Could not download the GitHub release archive: {exc}") from exc


def _install_files(staged_root: Path, members, version: str) -> int:
    updates = [(staged_root / relative, relative) for _, relative in members]
    updates.append((None, Path("VERSION")))
    temp_root = staged_root.parent
    backups = temp_root / "backups"
    installed = []

    try:
        for staged_file, relative in updates:
            destination = ROOT_DIR / relative
            resolved_root = ROOT_DIR.resolve()
            resolved_destination = destination.resolve()
            if not resolved_destination.is_relative_to(resolved_root):
                raise UpdateError(f"Refusing to write outside the install directory: {relative}")
            destination.parent.mkdir(parents=True, exist_ok=True)

            backup = None
            if destination.exists():
                backup = backups / relative
                backup.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(destination, backup)

            fd, temp_name = tempfile.mkstemp(prefix=".gaia-update-", dir=str(destination.parent))
            os.close(fd)
            temporary = Path(temp_name)
            try:
                if staged_file is None:
                    temporary.write_text(f"{version}\n", encoding="utf-8")
                else:
                    shutil.copy2(staged_file, temporary)
                os.replace(temporary, destination)
            finally:
                if temporary.exists():
                    temporary.unlink()
            installed.append((destination, backup))
    except Exception as exc:
        rollback_errors = []
        for destination, backup in reversed(installed):
            try:
                if backup is None:
                    destination.unlink(missing_ok=True)
                else:
                    shutil.copy2(backup, destination)
            except OSError as rollback_error:
                rollback_errors.append(str(rollback_error))
        if rollback_errors:
            raise UpdateError(
                f"Update failed ({exc}); rollback also failed: {'; '.join(rollback_errors)}"
            ) from exc
        if isinstance(exc, UpdateError):
            raise
        raise UpdateError(f"Could not install the release files: {exc}") from exc

    return len(updates) - 1


def install_latest_release(release: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    release = _validate_release(release) if release is not None else fetch_latest_release()
    current_version = get_current_version()
    tag = release["tag_name"]
    if versions_match(current_version, tag):
        return {"updated": False, "version": tag, "release": release, "files_updated": 0}

    try:
        with tempfile.TemporaryDirectory(prefix="gaia-update-") as temp_dir:
            temp_root = Path(temp_dir)
            archive_path = temp_root / "release.zip"
            staged_root = temp_root / "staged"
            staged_root.mkdir()

            with httpx.Client(headers=_HEADERS, timeout=60, follow_redirects=True) as client:
                _download_archive(client, release["zipball_url"], archive_path)

            try:
                with zipfile.ZipFile(archive_path) as archive:
                    members = _safe_archive_paths(archive)
                    for info, relative in members:
                        destination = staged_root / relative
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        with archive.open(info) as source, destination.open("wb") as output:
                            shutil.copyfileobj(source, output)
                        permissions = stat.S_IMODE(info.external_attr >> 16)
                        if permissions:
                            os.chmod(destination, permissions)
            except (OSError, zipfile.BadZipFile, RuntimeError) as exc:
                raise UpdateError(f"Could not unpack the GitHub release archive: {exc}") from exc

            count = _install_files(staged_root, members, tag)
    except httpx.RequestError as exc:
        raise UpdateError(f"Could not download the GitHub release archive: {exc}") from exc

    return {"updated": True, "version": tag, "release": release, "files_updated": count}
