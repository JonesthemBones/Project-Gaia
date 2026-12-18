from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path


ROOT_DIR = Path(__file__).resolve().parent
VERSION_FILE = ROOT_DIR / "VERSION"
OUTPUT_DIR = ROOT_DIR / "release_build"
PACKAGE_FILES = (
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


def build_release(output_dir: Path = OUTPUT_DIR) -> tuple[Path, Path]:
    version = VERSION_FILE.read_text(encoding="utf-8").strip()
    if not re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", version):
        raise ValueError("VERSION must contain a stable MAJOR.MINOR.PATCH version.")

    missing_files = [
        relative_path
        for relative_path in PACKAGE_FILES
        if not (ROOT_DIR / relative_path).is_file()
    ]
    if missing_files:
        raise FileNotFoundError(
            "Required release files are missing: " + ", ".join(missing_files)
        )

    output_dir.mkdir(parents=True, exist_ok=True)
    archive_path = output_dir / "Gaia-v{}.zip".format(version)
    checksum_path = archive_path.with_suffix(".zip.sha256")
    archive_root = "Project-Gaia-{}".format(version)

    with zipfile.ZipFile(
        archive_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9
    ) as archive:
        for relative_path in PACKAGE_FILES:
            archive.write(
                ROOT_DIR / relative_path,
                "{}/{}".format(archive_root, relative_path),
            )

    digest = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    checksum_path.write_text(
        "{}  {}\n".format(digest, archive_path.name), encoding="ascii"
    )
    return archive_path, checksum_path


if __name__ == "__main__":
    archive, checksum = build_release()
    print("Created {}".format(archive))
    print("Created {}".format(checksum))
