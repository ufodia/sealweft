"""Install in synthetic project directories, never in the running user's home."""
import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


REPO = Path(__file__).resolve().parents[1]


class Install(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="sealweft project ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.codex = self.root / ".agents" / "skills" / "sealweft"
        self.claude = self.root / ".claude" / "skills" / "sealweft"

    def call(self, *args, code=0):
        p = subprocess.run([sys.executable, "-I", "-B", REPO / "tools" / "install_skill.py",
                            "--scope", "project", "--host", "both", *args],
                           cwd=self.root, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, code, (p.stdout, p.stderr))

    def test_preview_and_idempotent_install_with_working_demo(self):
        self.call("--dry-run")
        self.assertEqual(list(self.root.iterdir()), [])
        self.call()
        self.call()

        def snapshot(directory):
            return {p.relative_to(directory): hashlib.sha256(p.read_bytes()).digest()
                    for p in directory.rglob("*") if p.is_file() and "__pycache__" not in p.parts}

        for target in (self.codex, self.claude):
            self.assertEqual(snapshot(REPO / "skills" / "sealweft"), snapshot(target))
            subprocess.run([sys.executable, "-I", "-B", target / "scripts" / "sealweft.py", "demo"],
                           cwd=self.root, capture_output=True, timeout=15, check=True)

    def test_preserve_other_host_and_changed_copy(self):
        self.claude.mkdir(parents=True)
        existing = self.claude / "SKILL.md"
        existing.write_bytes(b"local edit")
        self.call(code=1)
        self.assertFalse(self.codex.exists())
        self.assertEqual(existing.read_bytes(), b"local edit")
