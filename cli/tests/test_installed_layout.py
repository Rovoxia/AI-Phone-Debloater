"""
AI-Phone-Debloater — The installed layout: src/ with VERSION beside it, in a folder of the user
(a copy of src/ in a temporary folder, started the way the launchers start it)
"""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI_SRC = Path(__file__).resolve().parent.parent / "src"


class TestVersionOfAnInstalledCopy(unittest.TestCase):
    """The engine and the bridge report the version of their own install."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve() / "home"  # the folder that holds the install folder
        self.install = self.home / "install"
        shutil.copytree(CLI_SRC, self.install / "src", ignore=shutil.ignore_patterns("__pycache__"))

    def version(self, script, cwd=None):
        """What `script --version` of the copy prints."""
        done = subprocess.run([sys.executable, str(self.install / "src" / script), "--version"], capture_output=True, text=True,
                              cwd=cwd or self.home, timeout=60, check=False)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_version_beside_src_is_reported(self):
        (self.install / "VERSION").write_text("9.9.9\n", encoding="utf-8")
        (self.home / "VERSION").write_text("7.7.7\n", encoding="utf-8")  # a file of the user, one level above the install folder
        self.assertEqual(self.version("bridge_server.py"), "AI-Phone-Debloater Bridge Server v9.9.9")
        self.assertEqual(self.version("debloat_engine.py"), "debloat_engine.py 9.9.9")

    def test_version_file_of_the_current_folder_is_not_read(self):
        project = self.home / "a project of the user"
        project.mkdir()
        (project / "VERSION").write_text("7.7.7\n", encoding="utf-8")
        self.assertEqual(self.version("bridge_server.py", cwd=project), "AI-Phone-Debloater Bridge Server v1.0.0")
        self.assertEqual(self.version("debloat_engine.py", cwd=project), "debloat_engine.py 1.0.0")


if __name__ == "__main__":
    unittest.main()
