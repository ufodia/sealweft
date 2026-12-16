"""Provision ONLY the two pinned age tools in a fresh disposable CI directory."""
from __future__ import annotations

import hashlib
from io import BytesIO
import os
from pathlib import Path
import platform
import subprocess
import tarfile
import tempfile
import urllib.request
import zipfile


VERSION = "v1.4.0"
ASSETS = {
    "Windows": ("windows-amd64.zip", "127128b0b996b289f83515cf623665c720260cbfbb3546fbf5954e5f50b7b45f"),
    "Linux": ("linux-amd64.tar.gz", "63d2f666efd5456eff86c956449ecb322f2b6eb6c5a5af4714ebb318650867cd"),
}


def provision() -> None:
    if platform.machine().lower() not in {"x86_64", "amd64"} or platform.system() not in ASSETS:
        raise SystemExit("The full test matrix targets x64 Windows and Linux.")
    suffix, pin = ASSETS[platform.system()]
    filename = f"age-{VERSION}-{suffix}"
    url = f"https://github.com/FiloSottile/age/releases/download/{VERSION}/{filename}"
    with urllib.request.urlopen(url, timeout=60) as response:
        payload = response.read(32 * 1024 * 1024)
    if hashlib.sha256(payload).hexdigest() != pin:
        raise SystemExit("Release digest mismatch. No tool installed.")
    folder = Path(tempfile.mkdtemp(prefix="sealweft-ci-", dir=os.environ["RUNNER_TEMP"]))
    for name in ("age", "age-keygen"):
        if suffix.endswith(".zip"):
            name += ".exe"
            with zipfile.ZipFile(BytesIO(payload)) as package:
                data = package.read("age/" + name)
        else:
            with tarfile.open(fileobj=BytesIO(payload), mode="r:gz") as package:
                member = package.getmember("age/" + name)
                if not member.isfile():
                    raise SystemExit("Expected a regular program file.")
                data = package.extractfile(member).read()
        target = folder / name
        with target.open("xb") as out:
            out.write(data)
        target.chmod(0o700)
        if subprocess.check_output([target, "--version"], timeout=10).strip() != VERSION.encode():
            raise SystemExit("Unexpected program version.")
    with open(os.environ["GITHUB_PATH"], "a", encoding="utf-8") as paths:
        print(folder, file=paths)
    print(f"Checked {filename} and both executable versions.")


if __name__ == "__main__":
    if os.getenv("GITHUB_ACTIONS") != "true":
        raise SystemExit("CI only. For local checks use tools/test.py with tools already on PATH.")
    provision()
