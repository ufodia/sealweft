"""The same offline tests run locally and on CI. Require all optional tools in CI."""
from pathlib import Path
import sys
import unittest


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    suite = unittest.defaultTestLoader.discover(str(root / "tests"))
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.testsRun or not result.wasSuccessful():
        sys.exit(1)
    if result.skipped and "--require-all" in sys.argv:
        sys.exit("Incomplete run. Check age, age-keygen and ssh-keygen on PATH.")
