from __future__ import annotations

import datetime
import hashlib
import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


ROOT_DIR = Path(__file__).resolve().parent
GITHUB_REPOSITORY = "JonesthemBones/Project-Gaia"
GITHUB_BRANCH = "main"
UPDATE_FILE_PATHS = (
    "GaiaUpdater.py",
    "App/Gaia.py",
    "App/app.js",
    "App/index.html",
    "App/style.css",
    "Start Gaia.bat",
)
MAX_UPDATE_RESPONSE_BYTES = 2_000_000
MAX_UPDATE_FILE_BYTES = 2_000_000
UPDATE_TIMEOUT_SECONDS = 10
UPDATE_LOCK = threading.Lock()


class UpdateError(RuntimeError):
    pass


def _fetch_update_bytes(url: str, max_bytes: int) -> bytes:
    request = Request(
        url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": "Gaia-AI-Harness",
        },
    )
    try:
        with urlopen(request, timeout=UPDATE_TIMEOUT_SECONDS) as response:
            content = response.read(max_bytes + 1)
    except HTTPError as error:
        raise UpdateError(
            "GitHub update request failed with HTTP {}.".format(error.code)
        ) from error
    except URLError as error:
        raise UpdateError(
            "Could not reach GitHub to check for updates: {}".format(error.reason)
        ) from error
    except TimeoutError as error:
        raise UpdateError("The GitHub update request timed out.") from error
    except OSError as error:
        raise UpdateError(
            "Could not read the GitHub update response: {}".format(error)
        ) from error

    if len(content) > max_bytes:
        raise UpdateError("GitHub returned an update file that is too large.")
    return content


def _fetch_update_json(url: str) -> dict:
    content = _fetch_update_bytes(url, MAX_UPDATE_RESPONSE_BYTES)
    try:
        payload = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise UpdateError("GitHub returned invalid update metadata.") from error
    if not isinstance(payload, dict):
        raise UpdateError("GitHub returned invalid update metadata.")
    return payload


def _is_git_sha(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 40
        and all(character in "0123456789abcdef" for character in value.lower())
    )


def _git_blob_sha(content: bytes) -> str:
    content = content.replace(b"\r\n", b"\n")
    header = "blob {}\0".format(len(content)).encode("ascii")
    return hashlib.sha1(header + content).hexdigest()


def _get_update_snapshot() -> tuple[str, dict[str, str]]:
    api_root = "https://api.github.com/repos/{}".format(GITHUB_REPOSITORY)
    commit = _fetch_update_json(
        "{}/commits/{}".format(api_root, GITHUB_BRANCH)
    )
    commit_sha = commit.get("sha")
    commit_data = commit.get("commit")
    tree_data = commit_data.get("tree") if isinstance(commit_data, dict) else None
    tree_sha = tree_data.get("sha") if isinstance(tree_data, dict) else None
    if not _is_git_sha(commit_sha) or not _is_git_sha(tree_sha):
        raise UpdateError("GitHub returned invalid update metadata.")

    tree = _fetch_update_json(
        "{}/git/trees/{}?recursive=1".format(api_root, tree_sha)
    )
    entries = tree.get("tree")
    if tree.get("truncated") is True or not isinstance(entries, list):
        raise UpdateError("GitHub returned an incomplete update file list.")

    remote_files: dict[str, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        path = entry.get("path")
        if path not in UPDATE_FILE_PATHS:
            continue
        sha = entry.get("sha")
        if entry.get("type") == "blob" and _is_git_sha(sha):
            remote_files[path] = sha

    missing_files = [path for path in UPDATE_FILE_PATHS if path not in remote_files]
    if missing_files:
        raise UpdateError(
            "GitHub is missing expected Gaia update files: {}.".format(
                ", ".join(missing_files)
            )
        )
    return commit_sha, remote_files


def _local_update_file(relative_path: str) -> Path:
    root = ROOT_DIR.resolve()
    path = root.joinpath(*relative_path.split("/"))
    try:
        path.resolve().relative_to(root)
    except ValueError as error:
        raise UpdateError(
            "Update path resolves outside the Gaia folder: {}.".format(relative_path)
        ) from error
    return path


def _changed_update_files(remote_files: dict[str, str]) -> list[str]:
    changed = []
    for relative_path in UPDATE_FILE_PATHS:
        local_path = _local_update_file(relative_path)
        try:
            local_content = local_path.read_bytes()
        except FileNotFoundError:
            changed.append(relative_path)
            continue
        except OSError as error:
            raise UpdateError(
                "Could not read {}: {}".format(relative_path, error)
            ) from error
        if _git_blob_sha(local_content) != remote_files[relative_path]:
            changed.append(relative_path)
    return changed


def check_for_updates() -> dict:
    with UPDATE_LOCK:
        commit_sha, remote_files = _get_update_snapshot()
        changed = _changed_update_files(remote_files)
    return {
        "available": bool(changed),
        "latest_commit": commit_sha[:7],
        "files": changed,
    }


def _atomic_write(path: Path, content: bytes) -> None:
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=str(path.parent), prefix=".gaia-update-", delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            temporary_file.write(content)
        os.replace(str(temporary_path), str(path))
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def apply_update() -> dict:
    with UPDATE_LOCK:
        commit_sha, remote_files = _get_update_snapshot()
        changed = _changed_update_files(remote_files)
        if not changed:
            return {
                "updated": False,
                "latest_commit": commit_sha[:7],
                "files": [],
                "backup_path": None,
            }

        updated_contents: dict[str, bytes] = {}
        for relative_path in changed:
            url = "https://raw.githubusercontent.com/{}/{}/{}".format(
                GITHUB_REPOSITORY,
                commit_sha,
                quote(relative_path, safe="/"),
            )
            content = _fetch_update_bytes(url, MAX_UPDATE_FILE_BYTES)
            if _git_blob_sha(content) != remote_files[relative_path]:
                raise UpdateError(
                    "GitHub update file verification failed for {}.".format(
                        relative_path
                    )
                )
            updated_contents[relative_path] = content

        timestamp = datetime.datetime.now(datetime.timezone.utc).strftime(
            "%Y%m%dT%H%M%S%fZ"
        )
        backup_relative = "Data/updates/backups/{}".format(timestamp)
        backup_root = _local_update_file(backup_relative)
        original_contents: dict[str, Optional[bytes]] = {}
        try:
            for relative_path in changed:
                target = _local_update_file(relative_path)
                try:
                    original = target.read_bytes()
                except FileNotFoundError:
                    original = None
                original_contents[relative_path] = original
                if original is not None:
                    backup_path = backup_root.joinpath(*relative_path.split("/"))
                    backup_path.parent.mkdir(parents=True, exist_ok=True)
                    backup_path.write_bytes(original)
        except OSError as error:
            raise UpdateError(
                "Could not create update backups: {}".format(error)
            ) from error

        changed_on_disk = []
        try:
            for relative_path in changed:
                target = _local_update_file(relative_path)
                target.parent.mkdir(parents=True, exist_ok=True)
                _atomic_write(target, updated_contents[relative_path])
                changed_on_disk.append(relative_path)
        except OSError as error:
            rollback_failed = False
            for relative_path in reversed(changed_on_disk):
                target = _local_update_file(relative_path)
                original = original_contents[relative_path]
                try:
                    if original is None:
                        target.unlink()
                    else:
                        _atomic_write(target, original)
                except OSError:
                    rollback_failed = True
            if rollback_failed:
                raise UpdateError(
                    "The update failed and could not be fully rolled back. "
                    "Backups are available at {}.".format(backup_relative)
                ) from error
            raise UpdateError(
                "The update failed; previous files were restored. "
                "Backups are available at {}.".format(backup_relative)
            ) from error

    return {
        "updated": True,
        "latest_commit": commit_sha[:7],
        "files": changed,
        "backup_path": backup_relative,
    }
