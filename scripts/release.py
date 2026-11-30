#!/usr/bin/env python3
"""Release helper for network_engineer_tools (cross-platform Python).

When you run something like:
  python scripts/release.py v0.0.2 --push --remote github

the script:
- Ensures a clean git tree and that the tag does not already exist
- Updates APP_VERSION in app_version.py and the version lines in both READMEs
- Verifies `python -c ... APP_VERSION` matches the tag
- Creates a commit and annotated tag
- If --push is set, pushes the branch and tag to --remote

Usage:
  python scripts/release.py v0.0.2 --remote github
  python scripts/release.py v0.0.2 --push --remote github
  python scripts/release.py v0.0.2 --remote github --dry-run
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

TAG_PATTERN = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$")
APP_VERSION_PATTERN = re.compile(
    r'^(APP_VERSION\s*=\s*")([^"]+)(")',
    re.MULTILINE,
)
README_ZH_PATTERN = re.compile(
    r"^(当前版本：)(v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?)",
    re.MULTILINE,
)
README_EN_PATTERN = re.compile(
    r"^(Current version:\s*)(v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?)",
    re.MULTILINE,
)


def die(message: str, code: int = 1) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(code)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a version bump commit and annotated tag for release."
    )
    parser.add_argument(
        "tag",
        help="Release tag, e.g. v0.0.2 or v0.0.2-rc.1",
    )
    parser.add_argument(
        "--remote",
        required=True,
        help="Git remote name to push to (e.g. github, origin)",
    )
    parser.add_argument(
        "--push",
        action="store_true",
        help="Push the current branch and tag to the remote",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print actions only; do not modify files or run git writes",
    )
    return parser.parse_args(argv)


def run_git(
    args: list[str],
    *,
    dry_run: bool,
    cwd: Path,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    if dry_run:
        print("git " + " ".join(args))
        return subprocess.CompletedProcess(args=["git", *args], returncode=0, stdout="", stderr="")
    result = subprocess.run(
        ["git", *args],
        check=False,
        text=True,
        capture_output=True,
        cwd=str(cwd),
    )
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        die(f"git {' '.join(args)} failed" + (f": {detail}" if detail else ""))
    return result


def run_checked_output(
    expected: str,
    command: list[str],
    *,
    dry_run: bool,
    cwd: Path | None = None,
) -> None:
    if dry_run:
        print(" ".join(command))
        return
    result = subprocess.run(
        command,
        check=False,
        text=True,
        capture_output=True,
        cwd=str(cwd) if cwd else None,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        die(f"{' '.join(command)} failed" + (f": {detail}" if detail else ""))
    output = (result.stdout or "").replace("\r", "").strip()
    if output != expected:
        die(f"Expected '{expected}' but got '{output}'.")


def replace_once(path: Path, pattern: re.Pattern[str], replacement: str, label: str) -> str:
    text = path.read_text(encoding="utf-8")
    new_text, count = pattern.subn(replacement, text, count=1)
    if count != 1:
        die(f"Could not update {label} in {path}.")
    return new_text


def update_version_files(repo_root: Path, tag: str, *, dry_run: bool) -> list[Path]:
    version_py = repo_root / "app_version.py"
    readme_zh = repo_root / "README.md"
    readme_en = repo_root / "README_EN.md"

    if dry_run:
        print(f"Would set APP_VERSION and README version lines to {tag}.")
        return [version_py, readme_zh, readme_en]

    version_text = replace_once(
        version_py,
        APP_VERSION_PATTERN,
        rf"\1{tag}\3",
        "APP_VERSION",
    )
    readme_zh_text = replace_once(
        readme_zh,
        README_ZH_PATTERN,
        rf"\g<1>{tag}",
        "当前版本",
    )
    readme_en_text = replace_once(
        readme_en,
        README_EN_PATTERN,
        rf"\g<1>{tag}",
        "Current version",
    )

    version_py.write_text(version_text, encoding="utf-8")
    readme_zh.write_text(readme_zh_text, encoding="utf-8")
    readme_en.write_text(readme_en_text, encoding="utf-8")
    return [version_py, readme_zh, readme_en]


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    tag = args.tag
    remote = args.remote
    dry_run = args.dry_run

    if not TAG_PATTERN.fullmatch(tag):
        die(f"Tag must look like v1.2.3 or v1.2.3-rc.1, got: {tag}")

    repo_root_result = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        check=False,
        text=True,
        capture_output=True,
    )
    if repo_root_result.returncode != 0:
        die("This script must be run inside a git repository.")
    repo_root = Path(repo_root_result.stdout.strip())

    # Fail if there are unstaged or staged changes to tracked files.
    dirty = subprocess.run(["git", "diff", "--quiet", "--exit-code"], cwd=repo_root)
    if dirty.returncode != 0:
        die("Tracked files have unstaged changes. Commit or stash them before releasing.")
    staged = subprocess.run(["git", "diff", "--cached", "--quiet", "--exit-code"], cwd=repo_root)
    if staged.returncode != 0:
        die("Tracked files have staged changes. Commit or stash them before releasing.")

    existing = subprocess.run(
        ["git", "tag", "--list", tag],
        cwd=repo_root,
        check=False,
        text=True,
        capture_output=True,
    )
    if (existing.stdout or "").strip():
        die(f"Tag '{tag}' already exists.")

    remote_check = subprocess.run(
        ["git", "remote", "get-url", remote],
        cwd=repo_root,
        check=False,
        text=True,
        capture_output=True,
    )
    if remote_check.returncode != 0:
        die(f"Git remote '{remote}' does not exist.")

    changed_files = update_version_files(repo_root, tag, dry_run=dry_run)

    run_checked_output(
        f"network_engineer_tools {tag}",
        [
            sys.executable,
            "-c",
            "from app_version import APP_VERSION; print(f'network_engineer_tools {APP_VERSION}')",
        ],
        dry_run=dry_run,
        cwd=repo_root,
    )

    rel_paths = [str(path.relative_to(repo_root)) for path in changed_files]
    run_git(["add", *rel_paths], dry_run=dry_run, cwd=repo_root)
    run_git(["commit", "-m", f"Release {tag}"], dry_run=dry_run, cwd=repo_root)
    run_git(["tag", "-a", tag, "-m", f"Release {tag}"], dry_run=dry_run, cwd=repo_root)

    if args.push:
        run_git(["push", remote, "HEAD"], dry_run=dry_run, cwd=repo_root)
        run_git(["push", remote, tag], dry_run=dry_run, cwd=repo_root)
        print(f"Released {tag} and pushed branch + tag to '{remote}'.")
    else:
        print(f"Created release commit and tag {tag}.")
        print(f"Push with: git push {remote} HEAD && git push {remote} {tag}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
