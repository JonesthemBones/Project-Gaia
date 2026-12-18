from __future__ import annotations

import datetime
import os
import subprocess
import threading
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
GITHUB_REPOSITORY = "JonesthemBones/Project-Gaia"
GITHUB_BRANCH = "main"
UPDATE_FILE_PATHS = (
    "GaiaUpdater.py",
    "App/Backend/Gaia.py",
    "App/Interactions/app.js",
    "App/Interactions/markdown.js",
    "App/Pages/index.html",
    "App/Styling/style.css",
    "Start Gaia.bat",
)
UPDATE_TIMEOUT_SECONDS = 30
UPDATE_LOCK = threading.Lock()


class UpdateError(RuntimeError):
    pass


def _run_git(args: list[str], failure_message: str, allow_failure: bool = False):
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("GAIA_")
    }
    environment["GIT_TERMINAL_PROMPT"] = "0"
    environment["GCM_INTERACTIVE"] = "never"
    try:
        result = subprocess.run(
            ["git"] + args,
            cwd=str(ROOT_DIR),
            capture_output=True,
            text=True,
            timeout=UPDATE_TIMEOUT_SECONDS,
            env=environment,
            check=False,
        )
    except FileNotFoundError as error:
        raise UpdateError("Git is required for automatic updates.") from error
    except subprocess.TimeoutExpired as error:
        raise UpdateError("The Git update operation timed out.") from error

    if result.returncode != 0 and not allow_failure:
        raise UpdateError(failure_message)
    return result


def _validate_checkout() -> None:
    root_result = _run_git(
        ["rev-parse", "--show-toplevel"],
        "Automatic updates require a Git checkout of Project Gaia. "
        "ZIP downloads do not include Git metadata; clone the repository with Git "
        "to enable automatic updates.",
    )
    try:
        repository_root = Path(root_result.stdout.strip()).resolve()
    except OSError as error:
        raise UpdateError("Could not locate the Gaia Git checkout.") from error
    if repository_root != ROOT_DIR.resolve():
        raise UpdateError("Automatic updates must run from the Gaia repository root.")

    remote_result = _run_git(
        ["remote", "get-url", "origin"],
        "This checkout does not have the expected GitHub origin.",
    )
    expected_remotes = {
        "https://github.com/jonesthembones/project-gaia",
        "https://github.com/jonesthembones/project-gaia.git",
        "git@github.com:jonesthembones/project-gaia.git",
        "ssh://git@github.com/jonesthembones/project-gaia.git",
    }
    if remote_result.stdout.strip().lower() not in expected_remotes:
        raise UpdateError("The configured origin is not the Gaia GitHub repository.")

    branch_result = _run_git(
        ["symbolic-ref", "--quiet", "--short", "HEAD"],
        "Automatic updates require the main branch to be checked out.",
    )
    if branch_result.stdout.strip() != GITHUB_BRANCH:
        raise UpdateError("Automatic updates are only available on the main branch.")


def _fetch_latest() -> None:
    _run_git(
        [
            "fetch",
            "--quiet",
            "origin",
            "+refs/heads/main:refs/remotes/origin/main",
        ],
        "Could not check GitHub for updates. Check your connection and GitHub access.",
    )


def _revision(revision: str) -> str:
    result = _run_git(
        ["rev-parse", "--verify", revision],
        "Could not read the local or GitHub version.",
    )
    return result.stdout.strip()


def _remote_is_fast_forward(local_revision: str, remote_revision: str) -> bool:
    result = _run_git(
        ["merge-base", "--is-ancestor", local_revision, remote_revision],
        "Could not compare the local and GitHub versions.",
        allow_failure=True,
    )
    if result.returncode == 0:
        return True
    if result.returncode == 1:
        return False
    raise UpdateError("Could not compare the local and GitHub versions.")


def _changed_files() -> list[str]:
    result = _run_git(
        ["diff", "--name-only", "HEAD", "origin/main"],
        "Could not list the GitHub updates.",
    )
    return [path for path in result.stdout.splitlines() if path]


def _check_for_updates() -> dict:
    _validate_checkout()
    _fetch_latest()
    local_revision = _revision("HEAD")
    remote_revision = _revision("origin/main")
    if local_revision == remote_revision:
        return {
            "available": False,
            "latest_commit": remote_revision[:7],
            "files": [],
        }
    if not _remote_is_fast_forward(local_revision, remote_revision):
        raise UpdateError(
            "The local main branch has diverged from GitHub. No files were changed."
        )
    return {
        "available": True,
        "latest_commit": remote_revision[:7],
        "files": _changed_files(),
    }


def check_for_updates() -> dict:
    with UPDATE_LOCK:
        return _check_for_updates()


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
        raise UpdateError(
            "Could not create update backups: {}".format(error)
        ) from error
    return backup_relative


def _has_tracked_changes() -> bool:
    result = _run_git(
        ["status", "--porcelain", "--untracked-files=no"],
        "Could not inspect local Git changes.",
    )
    return bool(result.stdout.strip())


def apply_update() -> dict:
    with UPDATE_LOCK:
        status = _check_for_updates()
        if not status["available"]:
            return {
                "updated": False,
                "latest_commit": status["latest_commit"],
                "files": [],
                "backup_path": None,
            }
        if _has_tracked_changes():
            raise UpdateError(
                "Update paused because tracked files have local changes. "
                "Commit or stash them, then try again."
            )

        backup_relative = _backup_app_files()
        _run_git(
            ["merge", "--ff-only", "--no-edit", "origin/main"],
            "Git could not safely fast-forward the update. "
            "Previous app files are backed up at {}.".format(backup_relative),
        )
        updated_revision = _revision("HEAD")

    return {
        "updated": True,
        "latest_commit": updated_revision[:7],
        "files": status["files"],
        "backup_path": backup_relative,
    }
