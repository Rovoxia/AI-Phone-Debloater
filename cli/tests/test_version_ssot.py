"""
Unit tests for Single-Source-of-Truth (SSOT) Version System.
Ensures zero drift across Python engine, bridge server, web manifests, and docs.
Standard library only (zero third-party dependencies).
"""
from __future__ import annotations

import ast
import contextlib
import io
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(REPO_ROOT / "cli"))
sys.path.insert(0, str(REPO_ROOT / "cli" / "src"))

import bridge_server
import debloat_engine
import sync_version


class TestVersionSSOT(unittest.TestCase):
    """Test suite ensuring root VERSION is strictly observed everywhere."""

    def setUp(self):
        self.version_file = REPO_ROOT / "VERSION"
        self.assertTrue(self.version_file.is_file(), "Root VERSION file must exist")
        self.version = self.version_file.read_text(encoding="utf-8").strip()

    def test_semver_format(self):
        """Verify root VERSION strictly adheres to Semantic Versioning (SemVer 2.0)."""
        pattern = r"^\d+\.\d+\.\d+(-[a-zA-Z0-9.]+)?(\+[a-zA-Z0-9.]+)?$"
        self.assertRegex(
            self.version,
            pattern,
            f"VERSION '{self.version}' is not valid SemVer (e.g., 1.0.0 or 1.1.1-alpha.1)",
        )

    def test_debloat_engine_version_sync(self):
        """Verify debloat_engine.__version__ matches root VERSION."""
        self.assertEqual(
            debloat_engine.__version__,
            self.version,
            f"debloat_engine.__version__ ({debloat_engine.__version__}) != VERSION ({self.version})",
        )

    def test_bridge_server_version_sync(self):
        """Verify bridge_server.VERSION matches root VERSION."""
        self.assertEqual(
            bridge_server.VERSION,
            self.version,
            f"bridge_server.VERSION ({bridge_server.VERSION}) != VERSION ({self.version})",
        )

    def test_web_package_json_version_sync(self):
        """Verify web/package.json version matches root VERSION."""
        pkg_file = REPO_ROOT / "web" / "package.json"
        self.assertTrue(pkg_file.is_file(), "web/package.json must exist")
        pkg_data = json.loads(pkg_file.read_text(encoding="utf-8"))
        self.assertEqual(
            pkg_data.get("version"),
            self.version,
            f"web/package.json version ({pkg_data.get('version')}) != VERSION ({self.version})",
        )

    def test_web_version_json_sync(self):
        """Verify web/src/data/version.json matches root VERSION."""
        v_json_file = REPO_ROOT / "web" / "src" / "data" / "version.json"
        self.assertTrue(v_json_file.is_file(), "web/src/data/version.json must exist")
        v_data = json.loads(v_json_file.read_text(encoding="utf-8"))
        self.assertEqual(
            v_data.get("version"),
            self.version,
            f"web/src/data/version.json version ({v_data.get('version')}) != VERSION ({self.version})",
        )

    def test_llms_full_version_sync(self):
        """Verify web/public/llms-full.txt contains the exact root VERSION."""
        llms_file = REPO_ROOT / "web" / "public" / "llms-full.txt"
        self.assertTrue(llms_file.is_file(), "web/public/llms-full.txt must exist")
        content = llms_file.read_text(encoding="utf-8")
        match = re.search(r"^Version:\s*([^\s\(\r\n]+)", content, re.MULTILINE)
        self.assertIsNotNone(match, "web/public/llms-full.txt must contain a 'Version:' line")
        self.assertEqual(
            match.group(1),
            self.version,
            f"web/public/llms-full.txt version ({match.group(1)}) != VERSION ({self.version})",
        )

    def test_sync_version_check_all_clean(self):
        """Verify sync_version.check_all() returns 0 errors against current workspace."""
        errors = sync_version.check_all()
        self.assertEqual(errors, [], f"Expected zero version drift errors, got: {errors}")

    def test_sync_version_drift_detection(self):
        """Verify sync_version.check_all() detects simulated version mismatch."""
        dummy_version = "99.99.99"
        errors = sync_version.check_all(dummy_version)
        self.assertGreaterEqual(
            len(errors),
            2,
            "Expected drift errors to be raised when checking mismatched version",
        )

    def test_changelog_section_is_the_body_of_one_version(self):
        """The release notes are one version's section: no heading, nothing of the neighbours."""
        text = "# Changelog\n\n## [Unreleased]\n\n- next\n\n## [1.1.0] - 2026-01-02\n\n### Fixed\n\n- b\n\n## [1.1] - 2026-01-01\n\n- a\n"
        self.assertEqual(sync_version.changelog_section(text, "1.1.0"), "### Fixed\n\n- b")
        self.assertEqual(sync_version.changelog_section(text, "1.1"), "- a")
        self.assertEqual(sync_version.changelog_section(text, "1.1.1"), "")
        self.assertEqual(sync_version.changelog_section(text.replace("- b", ""), "1.1.0"), "### Fixed")

    def test_changelog_has_notes_for_version(self):
        """The release workflow publishes this section of CHANGELOG.md as the notes of v<VERSION>."""
        changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        self.assertIn("\n- ", "\n" + sync_version.changelog_section(changelog, self.version))

    def test_check_reports_a_version_without_changelog_entries(self):
        """A VERSION that CHANGELOG.md has no entries for would fail the release: --check says so first."""
        self.assertTrue(any("CHANGELOG.md" in error for error in sync_version.check_all("99.99.99")))

    def test_a_section_without_an_entry_gives_no_release_notes(self):
        """A heading alone is no release note: --check and the release workflow fail on such a section."""
        with tempfile.TemporaryDirectory() as tmp:
            changelog = Path(tmp) / "CHANGELOG.md"
            changelog.write_text("## [1.1.0] - 2026-01-02\n\n### Fixed\n\n## [1.0.0] - 2026-01-01\n\n- a\n", encoding="utf-8")
            with patch.object(sync_version, "CHANGELOG_FILE", changelog):
                self.assertEqual(sync_version.release_notes("1.1.0"), "")
                self.assertEqual(sync_version.release_notes("1.0.0"), "- a")


SECURITY_ROWS = "| 1.4.x   | :white_check_mark: |\n| < 1.4   | :x: |\n"
SECURITY_TEXT = (
    "# Security Policy\n\n## Supported Versions\n\nSecurity updates apply to the latest release branch.\n\n"
    "| Version | Supported |\n|---------|-----------|\n" + SECURITY_ROWS + "\n## Reporting a Vulnerability\n"
)
# What --check says of a table that the sync cannot write into, and its last line when the sync can repair something.
# It quotes the rows as the sync pads them: copied from the message, they are the rows that the sync would write.
NOT_THE_TABLE = ("SECURITY.md: the version table is not in the form that the sync writes ('| 1.4.x   | :white_check_mark: |' and "
                 "'| < 1.4   | :x: |' right under a line of dashes that ends in '-|', no blank at the end of these lines, and no row "
                 "after them). Bring it to that form by hand: the sync does not")
SYNC_HINT = "Run 'python cli/sync_version.py' to synchronize."


class TestSecurityTable(unittest.TestCase):
    """SECURITY.md names the supported release line in two table rows; sync_version.py writes and checks them."""

    def repo(self, version: str, security: str | None = SECURITY_TEXT) -> Path:
        """A temp folder that sync_version takes for the repository, so that no test writes a real file."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        real_root = sync_version.REPO_ROOT
        for name, value in list(vars(sync_version).items()):
            if isinstance(value, Path):  # REPO_ROOT and every file that the tool reads or writes
                patcher = patch.object(sync_version, name, root / value.relative_to(real_root))
                patcher.start()
                self.addCleanup(patcher.stop)
        (root / "VERSION").write_text(version + "\n", encoding="utf-8")
        (root / "CHANGELOG.md").write_text(f"## [{version}] - 2026-01-01\n\n- An entry\n", encoding="utf-8")
        if security is not None:
            (root / "SECURITY.md").write_bytes(security.encode("utf-8"))
        return root

    def check(self) -> tuple[int, str]:
        """Exit code and stderr of `sync_version.py --check`."""
        with patch.object(sys, "argv", ["sync_version.py", "--check"]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            return sync_version.main(), err.getvalue()

    def test_sync_writes_the_release_line_of_version(self):
        """Both rows follow VERSION, the columns keep their width, and nothing else in the file changes."""
        for version, rows in (("2.7.3", "| 2.7.x   | :white_check_mark: |\n| < 2.7   | :x: |\n"),
                              ("1.10.0-rc.1", "| 1.10.x  | :white_check_mark: |\n| < 1.10  | :x: |\n")):
            with self.subTest(version=version):
                root = self.repo(version)
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(sync_version.sync_all(), version)
                self.assertIn(f"[sync] Updated SECURITY.md -> {version}", out.getvalue())
                self.assertEqual((root / "SECURITY.md").read_bytes(), SECURITY_TEXT.replace(SECURITY_ROWS, rows).encode("utf-8"))
                self.assertEqual(sync_version.check_all(), [])

    def test_check_fails_while_the_rows_are_stale(self):
        """--check ends with 1 and names the file and both rows; after a sync it ends with 0."""
        self.repo("1.5.0")
        code, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn("SECURITY.md has version rows ['1.4.x', '< 1.4'], expected ['1.5.x', '< 1.5']", err)
        self.assertIn(SYNC_HINT, err)
        with contextlib.redirect_stdout(io.StringIO()):
            sync_version.sync_all()
        self.assertEqual(self.check(), (0, ""))

    def test_check_names_the_sync_only_when_the_sync_repairs_something(self):
        """A CHANGELOG section is written by hand. When it is all that is missing, no line says to run the sync."""
        root = self.repo("1.5.0")
        (root / "CHANGELOG.md").write_text("## [1.4.0] - 2026-01-01\n\n- An entry\n", encoding="utf-8")
        self.assertIn(SYNC_HINT, self.check()[1])  # the rows of SECURITY.md are stale too, and the sync writes those
        with contextlib.redirect_stdout(io.StringIO()):
            sync_version.sync_all()
        only = "CHANGELOG.md lists no entry under '## [1.5.0]': the release notes are that section. Write it by hand: the sync does not"
        self.assertEqual(self.check(), (1, f"[ERROR] Version drift detected against root VERSION (v1.5.0):\n  - {only}\n"))

    def test_check_does_not_name_the_sync_for_a_file_that_the_sync_leaves_as_it_is(self):
        """A manifest that cannot be parsed, and an llms-full.txt without a "Version:" line: the sync repairs neither."""
        for path, text, said in (
                ("web/package.json", '{\n<<<<<<< HEAD\n  "version": "1.5.0"\n}\n', "  - Failed to read {}: "),
                ("web/package-lock.json", "{", "  - Failed to read {}: "),
                ("web/src/data/version.json", "", "  - Failed to read {}: "),
                ("web/public/llms-full.txt", "# Notes\n", "  - {} has no 'Version:' line. Add it by hand: the sync does not\n")):
            with self.subTest(path=path):
                root = self.repo("1.5.0", security=SECURITY_TEXT.replace("1.4", "1.5"))
                (root / path).parent.mkdir(parents=True)
                (root / path).write_text(text, encoding="utf-8")
                code, err = self.check()
                self.assertEqual(code, 1)
                self.assertIn(said.format(Path(path)), err)  # Path: the message names the file as the system writes it
                self.assertTrue(err.endswith("by hand: the sync does not\n"), err)  # the last line is the error, no hint follows
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    sync_version.sync_all()
                self.assertEqual((root / path).read_text(encoding="utf-8"), text)
                self.assertEqual(self.check(), (code, err))

    def test_check_names_the_sync_for_a_version_line_that_the_sync_rewrites(self):
        """The check reads no version in "Version: (draft)", but the sync writes that line anew: the hint is right there."""
        root = self.repo("1.5.0", security=SECURITY_TEXT.replace("1.4", "1.5"))
        (root / "web/public").mkdir(parents=True)
        (root / "web/public/llms-full.txt").write_text("# Notes\nVersion: (draft)\n", encoding="utf-8")
        self.assertIn(SYNC_HINT, self.check()[1])
        with contextlib.redirect_stdout(io.StringIO()):
            sync_version.sync_all()
        self.assertEqual(self.check(), (0, ""))

    def test_check_reports_a_file_without_the_table(self):
        """Rows that the tool cannot find are an error of --check; the sync has nothing to write there."""
        text = "# Security Policy\n\nWrite to the maintainer.\n"
        root = self.repo("1.4.0", security=text)
        self.assertFalse(sync_version.sync_security_md("1.4.0"))
        self.assertEqual((root / "SECURITY.md").read_bytes(), text.encode("utf-8"))
        self.assertEqual(sync_version.check_all(), [NOT_THE_TABLE])
        # The sync cannot repair this, so --check does not send the reader to it.
        self.assertEqual(self.check(), (1, f"[ERROR] Version drift detected against root VERSION (v1.4.0):\n  - {NOT_THE_TABLE}\n"))

    def test_a_table_with_a_third_row_is_reported_and_left_alone(self):
        """The two rows must be the whole table. Beside a third row the sync would name one release line twice,
        so it writes nothing there, and --check reports the table."""
        for version, rows in (("1.5.0", "| 1.5.x   | :white_check_mark: |\n" + SECURITY_ROWS),  # a row added above by hand
                              ("1.4.0", SECURITY_ROWS + "| 0.x     | :x: |\n")):  # a row below
            with self.subTest(rows=rows):
                text = SECURITY_TEXT.replace(SECURITY_ROWS, rows)
                root = self.repo(version, security=text)
                self.assertFalse(sync_version.sync_security_md(version))
                self.assertEqual((root / "SECURITY.md").read_bytes(), text.encode("utf-8"))
                (error,) = sync_version.check_all()
                self.assertEqual(error, NOT_THE_TABLE.replace("1.4", version[:3]))
                self.assertNotIn(SYNC_HINT, self.check()[1])

    def test_a_missing_file_is_skipped_like_the_other_targets(self):
        """Without SECURITY.md there is nothing to write and nothing to report, as for web/package.json."""
        self.repo("1.4.0", security=None)
        self.assertFalse(sync_version.sync_security_md("1.4.0"))
        self.assertEqual(sync_version.check_all(), [])

    def test_the_real_rows_are_what_the_sync_writes(self):
        """A sync with the real VERSION finds nothing to change in a copy of the real SECURITY.md, not even a space."""
        version = (REPO_ROOT / "VERSION").read_text(encoding="utf-8").strip()
        self.repo(version, security=(REPO_ROOT / "SECURITY.md").read_bytes().decode("utf-8"))
        self.assertEqual(sync_version.check_all(), [])
        self.assertFalse(sync_version.sync_security_md(version), "SECURITY.md does not hold the rows as sync_version.py writes them")


class TestToolsWriteLF(unittest.TestCase):
    """.gitattributes gives every checkout LF line ends. A text write without newline="\\n" writes CRLF on Windows,
    and git then lists the file as modified although nothing differs."""

    @staticmethod
    def text_writes(tree: ast.AST) -> list[ast.Call]:
        """Every call that writes a text file: write_text(), and open() with a mode that writes."""
        calls = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                name = getattr(node.func, "attr", getattr(node.func, "id", ""))
                modes = [arg.value for arg in node.args + [keyword.value for keyword in node.keywords if keyword.arg == "mode"]
                         if isinstance(arg, ast.Constant) and isinstance(arg.value, str)]
                if name == "write_text" or (name == "open" and any(re.fullmatch(r"[wax]t?\+?|rt?\+", mode) for mode in modes)):
                    calls.append(node)
        return calls

    def test_every_write_of_the_two_tools_passes_newline_lf(self):
        for tool in ("sync_version.py", "generate_rules_dataset.py"):
            writes = self.text_writes(ast.parse((REPO_ROOT / "cli" / tool).read_text(encoding="utf-8")))
            self.assertTrue(writes, f"cli/{tool}: no write found; this test does not see what the tool writes")
            for call in writes:
                newline = [keyword.value.value for keyword in call.keywords
                           if keyword.arg == "newline" and isinstance(keyword.value, ast.Constant)]
                self.assertEqual(newline, ["\n"], f'cli/{tool} line {call.lineno}: this write needs newline="\\n"')


if __name__ == "__main__":
    unittest.main()
