"""Install the local, reviewed skill directory into Codex or Claude Code."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import stat
import sys

SOURCE = Path(__file__).resolve().parents[1] / "skills" / "sealweft"
sys.path.insert(0, str(SOURCE / "scripts"))
from sw_io import Problem, inspect_path, publish, read_small

HOSTS = {"codex": ".agents", "claude": ".claude"}
FILES = (
    "SKILL.md", "agents/openai.yaml",
    "references/encryption.md", "references/limits.md", "references/verification.md",
    "scripts/sealweft.py", "scripts/sw_age.py", "scripts/sw_io.py",
    "scripts/sw_manifest.py", "scripts/sw_sign.py", "scripts/sw_zip.py",
)


def is_same(target: Path, files: dict[str, bytes]) -> bool:
    if not stat.S_ISDIR(inspect_path(target).st_mode):
        return False
    for name, data in files.items():
        if not os.path.lexists(target / name) or read_small(target / name, 1024**2) != data:
            return False
    # Extra modules in the import directory could affect the installed runtime.
    expected = {Path(name) for name in files}
    parents = {p.parent for p in expected}
    return all((entry.relative_to(target) in expected | parents)
               for path in parents for entry in (target / path).iterdir())


def install(root: Path, hosts: list[str], dry: bool) -> None:
    files = {name: read_small(SOURCE / name, 1024**2) for name in FILES}
    if not stat.S_ISDIR(inspect_path(root).st_mode):
        raise Problem("root", "Choose an existing local directory.")
    todo = []
    for host in hosts:
        parent = root / HOSTS[host] / "skills"
        for directory in (parent.parent, parent):
            if os.path.lexists(directory) and not stat.S_ISDIR(inspect_path(directory).st_mode):
                raise Problem("parent", "A skill parent exists as a file.")
        dest = parent / "sealweft"
        if os.path.lexists(dest):
            if not is_same(dest, files):
                raise Problem("existing", f"Existing {host} skill differs. Review and preserve that copy first.")
            print(f"Already matches  {dest}")
        else:
            todo.append(dest)
            if dry:
                print(f"Would create  {dest}")
    if dry:
        return
    for dest in todo:
        dest.parent.mkdir(parents=True, exist_ok=True)
        inspect_path(dest.parent)
        dest.mkdir()
        # Publish the entry point last. A failure never overwrites an older install.
        for name in sorted(files, key=lambda item: item == "SKILL.md"):
            path = dest / name
            path.parent.mkdir(exist_ok=True)
            with publish(path) as stream:
                stream.write(files[name])
        if not is_same(dest, files):
            raise Problem("copy", "Read-back failed. Inspect the new skill directory.")
        print(f"Installed and checked  {dest}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", choices=["codex", "claude", "both"], required=True)
    parser.add_argument("--scope", choices=["user", "project"], required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        install(Path.home() if args.scope == "user" else Path.cwd(),
                list(HOSTS) if args.host == "both" else [args.host], args.dry_run)
    except (Problem, OSError) as exc:
        sys.exit(f"Installation stopped. {exc}")
