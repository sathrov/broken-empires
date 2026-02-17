"""Build a Broken Empires release .zip package from PyInstaller output.

Usage:
    python build_release.py [--skip-build] [--dry-run] [--publish] [--sync-public]

Flags:
    --skip-build    Skip PyInstaller build, use existing dist/ output.
    --dry-run       List what would be included without creating the zip.
    --publish       Create a GitHub Release on sathrov/broken-empires and upload
                    the zip. Requires the gh CLI to be installed and authenticated.
                    Cannot be combined with --dry-run.
    --sync-public   Mirror client source code to the local clone of the public
                    repo (sathrov/broken-empires). Does NOT auto-commit or push.
                    Set BROKEN_EMPIRES_PUBLIC_REPO env var for custom clone path.

Prerequisites:
    - TIMOD_VERSION incremented in tw3_pipeline/mode.py
    - brokenempiresmod.pack placed in _build/releases/pack/brokenempiresmod.pack (built via RPFM)
    - PyInstaller installed: pip install -r requirements-dev.txt

Zip structure:
    brokenempires_v{N}.zip
    ├── BrokenEmpires.exe
    ├── be_cli.exe
    ├── _internal/
    └── game_data/
        └── brokenempiresmod.pack
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# PyInstaller spec files
CONNECTOR_SPEC = PROJECT_ROOT / "tools" / "ti_connector.spec"
CLI_SPEC = PROJECT_ROOT / "tools" / "ti_cli.spec"

# Build output — centralized under _build/
BUILD_ROOT = PROJECT_ROOT / "_build"
DIST_DIR = BUILD_ROOT / "dist"
CONNECTOR_DIST = DIST_DIR / "BrokenEmpires"
CLI_DIST = DIST_DIR / "be_cli"

# Pack file (manual build via RPFM)
PACK_SOURCE = BUILD_ROOT / "releases" / "pack" / "brokenempiresmod.pack"

# Output directory
RELEASES_DIR = BUILD_ROOT / "releases"

# GitHub public repo for releases
GITHUB_PUBLIC_REPO = "sathrov/broken-empires"

# Release manifest
LATEST_JSON = PROJECT_ROOT / "web" / "backend" / "timod_releases" / "latest.json"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def read_timod_version() -> int:
    """Read TIMOD_VERSION from tw3_pipeline/mode.py."""
    mode_path = PROJECT_ROOT / "be-client" / "tw3_pipeline" / "mode.py"
    text = mode_path.read_text(encoding="utf-8")
    match = re.search(r"^TIMOD_VERSION\s*=\s*(\d+)", text, re.MULTILINE)
    if not match:
        print("[FAIL] Cannot find TIMOD_VERSION in be-client/tw3_pipeline/mode.py")
        sys.exit(1)
    return int(match.group(1))


def sha256_file(filepath: Path) -> str:
    """Compute SHA256 hash of a file."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def run_pyinstaller(spec_path: Path, label: str) -> bool:
    """Run PyInstaller on a spec file.

    Args:
        spec_path: Path to the .spec file.
        label: Human-readable label for log output.

    Returns:
        True on success, False on failure.
    """
    print(f"\n[BUILD] {label}: {spec_path.name}")
    # Use a workpath inside the project to avoid antivirus (Avast) blocking
    # .exe creation. The project directory should be excluded in Avast.
    workpath = BUILD_ROOT / "pyinstaller_work"
    cmd = [
        sys.executable, "-m", "PyInstaller", "--noconfirm",
        "--workpath", str(workpath),
        "--distpath", str(DIST_DIR),
        str(spec_path),
    ]
    result = subprocess.run(cmd, cwd=str(PROJECT_ROOT))
    if result.returncode != 0:
        print(f"[FAIL] PyInstaller failed for {spec_path.name}")
        return False
    print(f"[OK] {label} built successfully")
    return True


def merge_internal_dirs() -> Path:
    """Merge _internal directories from both builds into a single location.

    The connector's _internal is used as the base; CLI-specific files are
    copied in (without overwriting existing files).

    Returns:
        Path to the merged output directory (CONNECTOR_DIST, which becomes
        the zip root).
    """
    connector_internal = CONNECTOR_DIST / "_internal"
    cli_internal = CLI_DIST / "_internal"

    if not connector_internal.exists():
        print(f"[FAIL] Connector _internal not found: {connector_internal}")
        sys.exit(1)

    # Copy CLI-specific files into connector _internal
    if cli_internal.exists():
        copied = 0
        for src_file in cli_internal.rglob("*"):
            if src_file.is_dir():
                continue
            rel = src_file.relative_to(cli_internal)
            dst_file = connector_internal / rel
            if not dst_file.exists():
                dst_file.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_file, dst_file)
                copied += 1
        print(f"[OK] Merged _internal: {copied} CLI-specific files added")
    else:
        print("[WARN] CLI _internal not found, skipping merge")

    # Copy be_cli.exe into the connector dist directory (same level as BrokenEmpires.exe)
    cli_exe = CLI_DIST / "be_cli.exe"
    if cli_exe.exists():
        shutil.copy2(cli_exe, CONNECTOR_DIST / "be_cli.exe")
        print("[OK] be_cli.exe copied to output directory")
    else:
        print(f"[FAIL] be_cli.exe not found: {cli_exe}")
        sys.exit(1)

    return CONNECTOR_DIST


def create_zip(output_dir: Path, version: int, has_pack: bool, dry_run: bool) -> Path | None:
    """Create the release zip (flat layout, no wrapper directory).

    Args:
        output_dir: Directory containing the merged build output.
        version: TIMOD_VERSION number.
        has_pack: Whether brokenempiresmod.pack is available.
        dry_run: If True, only list files without creating the zip.

    Returns:
        Path to the created zip file, or None if dry_run.
    """
    all_files = []  # (abs_path, zip_internal_path)

    # All files from output_dir go at zip root
    for file_path in sorted(output_dir.rglob("*")):
        if not file_path.is_file():
            continue
        rel = file_path.relative_to(output_dir)
        zip_path = str(rel).replace("\\", "/")
        all_files.append((file_path, zip_path))

    # Pack file goes under game_data/
    if has_pack:
        all_files.append((PACK_SOURCE, "game_data/brokenempiresmod.pack"))

    file_count = len(all_files)
    print(f"\n  Total files: {file_count}")

    if dry_run:
        print("\n[DRY RUN] Files that would be included:")
        for _, zip_path in all_files:
            print(f"  {zip_path}")
        print("\n[DRY RUN] No zip created.")
        return None

    # Create zip
    RELEASES_DIR.mkdir(parents=True, exist_ok=True)
    zip_name = f"brokenempires_v{version}.zip"
    zip_path = RELEASES_DIR / zip_name

    if zip_path.exists():
        print(f"\n[WARN] {zip_name} already exists, overwriting.")

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for abs_path, internal_path in all_files:
            zf.write(abs_path, internal_path)

    # Summary
    zip_size_mb = zip_path.stat().st_size / (1024 * 1024)
    zip_hash = sha256_file(zip_path)

    print()
    print(f"[OK] {zip_name} created ({zip_size_mb:.1f} MB, {file_count} files)")
    print(f"[OK] SHA256: {zip_hash}")
    print(f"[OK] Path: {zip_path}")
    print()
    print("-" * 60)
    print("Next steps:")
    print(f"  1. Run with --publish to create a GitHub Release")
    print("  2. Update release_notes on server manifest")
    if not has_pack:
        print("  3. [MISSING] Build brokenempiresmod.pack with RPFM and re-run")
    print("-" * 60)

    return zip_path


def publish_release(zip_path: Path, version: int) -> None:
    """Create a GitHub Release and upload the zip artifact.

    Args:
        zip_path: Path to the release zip file.
        version: TIMOD_VERSION number.
    """
    print("\n" + "=" * 60)
    print("  Publishing to GitHub Releases")
    print("=" * 60)

    # Check gh CLI is available
    try:
        subprocess.run(
            ["gh", "--version"], capture_output=True, check=True,
        )
    except FileNotFoundError:
        print("[FAIL] gh CLI not found. Install it: https://cli.github.com/")
        sys.exit(1)
    except subprocess.CalledProcessError:
        print("[FAIL] gh CLI returned an error. Check your installation.")
        sys.exit(1)

    if not zip_path.exists():
        print(f"[FAIL] Zip file not found: {zip_path}")
        sys.exit(1)

    tag = f"v{version}"
    zip_name = zip_path.name

    # Read release notes from manifest
    release_notes = ""
    if LATEST_JSON.exists():
        manifest = json.loads(LATEST_JSON.read_text(encoding="utf-8"))
        release_notes = manifest.get("release_notes", "")
    if not release_notes:
        release_notes = f"Broken Empires v{version}"

    print(f"[OK] Tag: {tag}")
    print(f"[OK] Zip: {zip_name}")
    print(f"[OK] Notes: {release_notes}")

    # Try to create the release
    cmd_create = [
        "gh", "release", "create", tag,
        str(zip_path),
        "--repo", GITHUB_PUBLIC_REPO,
        "--title", f"Broken Empires v{version}",
        "--notes", release_notes,
    ]
    print(f"\n[PUBLISH] Creating release {tag}...")
    result = subprocess.run(cmd_create, capture_output=True, text=True)

    if result.returncode != 0:
        # Release may already exist — try uploading the asset instead
        print(f"[WARN] Create failed: {result.stderr.strip()}")
        print(f"[PUBLISH] Attempting to upload asset to existing release {tag}...")
        cmd_upload = [
            "gh", "release", "upload", tag,
            str(zip_path),
            "--repo", GITHUB_PUBLIC_REPO,
            "--clobber",
        ]
        result_upload = subprocess.run(cmd_upload, capture_output=True, text=True)
        if result_upload.returncode != 0:
            print(f"[FAIL] Upload failed: {result_upload.stderr.strip()}")
            sys.exit(1)
        print("[OK] Asset uploaded to existing release")
    else:
        print("[OK] GitHub Release created")

    # Build download URL
    download_url = (
        f"https://github.com/{GITHUB_PUBLIC_REPO}/releases/download/"
        f"{tag}/{zip_name}"
    )
    print(f"[OK] Download URL: {download_url}")

    # Update latest.json with download_url
    if LATEST_JSON.exists():
        manifest = json.loads(LATEST_JSON.read_text(encoding="utf-8"))
        manifest["download_url"] = download_url
        LATEST_JSON.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"[OK] Updated {LATEST_JSON.relative_to(PROJECT_ROOT)} with download_url")
    else:
        print(f"[WARN] Manifest not found at {LATEST_JSON}, skipping download_url update")

    print()
    print("-" * 60)
    print("GitHub Release published successfully.")
    print(f"  Download: {download_url}")
    print("-" * 60)


def _sync_ignore(directory: str, entries: list[str]) -> set[str]:
    """Return entries to ignore during shutil.copytree for --sync-public.

    Excludes: __pycache__, *.pyc, .timod_session, config.ini, logs/,
    *.db, output/, pack/
    """
    ignored = set()
    for entry in entries:
        entry_path = Path(directory) / entry
        # Directories to skip
        if entry in ("__pycache__", "logs", "output", "pack", "data",
                     "source_bdd_tw3", "obsolete"):
            ignored.add(entry)
            continue
        # Large documentation directory (modding KB, read-only reference)
        if entry.startswith("documentation modding"):
            ignored.add(entry)
            continue
        # Files to skip by name
        if entry in (".timod_session", "config.ini", "nul"):
            ignored.add(entry)
            continue
        # Windows reserved names (nul, nul.*)
        if entry.lower().startswith("nul."):
            ignored.add(entry)
            continue
        # Files to skip by extension
        if entry_path.is_file():
            if entry.endswith(".pyc") or entry.endswith(".db"):
                ignored.add(entry)
    return ignored


def sync_public() -> None:
    """Mirror client source code to the local clone of the public repo."""
    print("\n" + "=" * 60)
    print("  Syncing to public repo (sathrov/broken-empires)")
    print("=" * 60)

    # Resolve public repo path
    public_repo_env = os.environ.get("BROKEN_EMPIRES_PUBLIC_REPO")
    if public_repo_env:
        public_repo = Path(public_repo_env).resolve()
    else:
        public_repo = PROJECT_ROOT.parent / "broken-empires"

    if not public_repo.exists():
        print(f"[FAIL] Public repo clone not found at: {public_repo}")
        print()
        print("  Clone the repo first:")
        print(f"    git clone https://github.com/{GITHUB_PUBLIC_REPO}.git {public_repo}")
        print()
        print("  Or set BROKEN_EMPIRES_PUBLIC_REPO env var to a custom path.")
        sys.exit(1)

    print(f"[OK] Public repo path: {public_repo}")

    # Directories to mirror (source -> destination, relative to roots)
    dir_mappings = [
        ("be-client/tw3_pipeline", "be-client/tw3_pipeline"),
        ("be-client/timod_manager", "be-client/timod_manager"),
        ("be-client/mod_lua", "be-client/mod_lua"),
    ]

    # Individual files to copy (source relative to PROJECT_ROOT -> dest relative to public_repo)
    file_mappings = [
        ("tools/_entry_cli.py", "build/_entry_cli.py"),
        ("tools/_entry_connector.py", "build/_entry_connector.py"),
        ("tools/ti_cli.spec", "build/ti_cli.spec"),
        ("tools/ti_connector.spec", "build/ti_connector.spec"),
        ("tools/build_release.py", "build/build_release.py"),
        ("tools/requirements-dev.txt", "build/requirements-dev.txt"),
    ]

    total_files = 0

    # Sync directories
    for src_rel, dst_rel in dir_mappings:
        src_dir = PROJECT_ROOT / src_rel
        dst_dir = public_repo / dst_rel

        if not src_dir.exists():
            print(f"[WARN] Source directory not found, skipping: {src_rel}")
            continue

        # Clean destination before copying (remove stale files)
        if dst_dir.exists():
            shutil.rmtree(dst_dir)

        shutil.copytree(src_dir, dst_dir, ignore=_sync_ignore, dirs_exist_ok=False)

        # Count files copied
        count = sum(1 for f in dst_dir.rglob("*") if f.is_file())
        total_files += count
        print(f"[OK] {src_rel}/ -> {dst_rel}/ ({count} files)")

    # Sync individual files
    for src_rel, dst_rel in file_mappings:
        src_file = PROJECT_ROOT / src_rel
        dst_file = public_repo / dst_rel

        if not src_file.exists():
            print(f"[WARN] Source file not found, skipping: {src_rel}")
            continue

        dst_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src_file, dst_file)
        total_files += 1
        print(f"[OK] {src_rel} -> {dst_rel}")

    print()
    print("-" * 60)
    print(f"[OK] Synced {total_files} files to {public_repo}")
    print()
    print("Next steps:")
    print(f"  cd {public_repo}")
    print("  git status")
    print("  git add -A && git commit -m 'Sync client source from private repo'")
    print("  git push")
    print("-" * 60)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    skip_build = "--skip-build" in sys.argv
    dry_run = "--dry-run" in sys.argv
    publish = "--publish" in sys.argv
    do_sync_public = "--sync-public" in sys.argv

    if dry_run:
        skip_build = True

    if dry_run and publish:
        print("[FAIL] --publish cannot be combined with --dry-run")
        sys.exit(1)

    # --sync-public is independent — run it and exit
    if do_sync_public:
        sync_public()
        return

    print("=" * 60)
    print("  Broken Empires Release Builder (PyInstaller)")
    print("=" * 60)
    print()

    # Step 1: Read version
    version = read_timod_version()
    print(f"[OK] TIMOD_VERSION = {version}")

    # Step 2: Check pack file
    if PACK_SOURCE.exists():
        pack_size_mb = PACK_SOURCE.stat().st_size / (1024 * 1024)
        print(f"[OK] brokenempiresmod.pack found ({pack_size_mb:.1f} MB)")
        has_pack = True
    else:
        print(f"[WARN] brokenempiresmod.pack NOT found at {PACK_SOURCE}")
        print("       The zip will be created WITHOUT game_data/brokenempiresmod.pack")
        print("       Place it at: _build/releases/pack/brokenempiresmod.pack")
        has_pack = False

    # Step 3: Run PyInstaller builds (unless --skip-build)
    if not skip_build:
        if not run_pyinstaller(CONNECTOR_SPEC, "BrokenEmpires (UI)"):
            sys.exit(1)
        if not run_pyinstaller(CLI_SPEC, "be_cli (Pipeline CLI)"):
            sys.exit(1)
    else:
        print("\n[SKIP] PyInstaller build skipped (--skip-build)")
        # Verify dist directories exist
        if not CONNECTOR_DIST.exists():
            print(f"[FAIL] Expected dist directory not found: {CONNECTOR_DIST}")
            sys.exit(1)
        if not CLI_DIST.exists():
            print(f"[FAIL] Expected dist directory not found: {CLI_DIST}")
            sys.exit(1)

    # Step 4: Merge _internal directories
    output_dir = merge_internal_dirs()

    # Step 5: Create zip
    zip_path = create_zip(output_dir, version, has_pack, dry_run)

    # Step 6: Publish to GitHub Releases (if requested)
    if publish and zip_path:
        publish_release(zip_path, version)


if __name__ == "__main__":
    main()
