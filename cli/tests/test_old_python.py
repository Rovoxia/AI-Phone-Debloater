"""
AI-Phone-Debloater — the two files that people start directly, on a Python older than 3.11

No such Python runs the tests, so one is simulated in a subprocess: its datetime module has no UTC (the name came with
3.11) and its version is that of 3.10.
"""

import ast
import subprocess
import sys
import unittest
from pathlib import Path

CLI_SRC = Path(__file__).resolve().parent.parent / "src"

# argv: the file to run, then its arguments. sys.path[0] becomes the file's folder, as "python FILE" sets it.
OLD_PYTHON = """
import collections, datetime, os, runpy, sys
del datetime.UTC
sys.version_info = collections.namedtuple("version_info", "major minor micro releaselevel serial")(3, 10, 12, "final", 0)
sys.version = "3.10.12 (simulated)"
sys.argv = sys.argv[1:]
sys.path[0] = os.path.dirname(sys.argv[0])
runpy.run_path(sys.argv[0], run_name="__main__")
"""


class TestOldPython(unittest.TestCase):
    def test_file_started_on_an_old_python_says_what_it_needs_and_shows_no_traceback(self):
        for name, prefix in (("debloat_engine.py", "[ERR]"), ("bridge_server.py", "[bridge]")):
            path = CLI_SRC / name
            # --version: a file that does not look at the Python it runs on prints its version and ends. It starts nothing.
            run = subprocess.run([sys.executable, "-c", OLD_PYTHON, str(path), "--version"], check=False, capture_output=True, text=True,
                                 timeout=60)
            self.assertEqual((run.returncode, run.stdout, run.stderr),
                             (1, "", f"{prefix} AI-Phone-Debloater needs Python 3.11 or newer (found 3.10.12).\n"), name)
            # A Python reads the whole file before it runs its first line, which the subprocess cannot show: a statement
            # that came after 3.8 would end an older Python with a SyntaxError, whatever the file checks.
            ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 8))


if __name__ == "__main__":
    unittest.main()
