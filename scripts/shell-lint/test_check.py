import importlib.util
import os
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).with_name("check.py")
SPEC = importlib.util.spec_from_file_location("shell_lint_check", MODULE_PATH)
CHECK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECK)


class RepositoryTestCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.repository = Path(self.directory.name)
        self.git("init", "--quiet")
        self.git("config", "user.name", "Test User")
        self.git("config", "user.email", "test@example.com")

    def tearDown(self):
        self.directory.cleanup()

    def git(self, *arguments):
        return subprocess.run(
            ["git", *arguments],
            cwd=self.repository,
            check=True,
            capture_output=True,
            text=True,
        )

    def commit(self, message):
        self.git("add", "--all")
        self.git("commit", "--allow-empty", "--quiet", "-m", message)
        return self.git("rev-parse", "HEAD").stdout.strip()

    def write(self, name, content):
        path = self.repository / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def test_changed_shell_files_handles_spaces(self):
        base = self.commit("initial")
        self.write("shell files/hello world.sh", "#!/usr/bin/env bash\necho hello\n")
        head = self.commit("add shell file")

        self.assertEqual(
            CHECK.changed_shell_files(self.repository, base, head),
            [self.repository / "shell files/hello world.sh"],
        )

    def test_changed_shell_files_ignores_deleted_paths(self):
        self.write("removed.sh", "#!/usr/bin/env bash\necho removed\n")
        base = self.commit("add shell file")
        (self.repository / "removed.sh").unlink()
        head = self.commit("remove shell file")

        self.assertEqual(CHECK.changed_shell_files(self.repository, base, head), [])

    def test_changed_shell_files_returns_empty_for_non_shell_changes(self):
        base = self.commit("initial")
        self.write("notes.txt", "not shell\n")
        head = self.commit("add notes")

        self.assertEqual(CHECK.changed_shell_files(self.repository, base, head), [])

    def test_changed_shell_files_fails_closed_for_invalid_range(self):
        self.commit("initial")

        with self.assertRaises(CHECK.CheckError):
            CHECK.changed_shell_files(self.repository, "f" * 40, "e" * 40)

    def test_changed_shell_files_rejects_symlink(self):
        base = self.commit("initial")
        target = self.write("target", "content\n")
        (self.repository / "linked.sh").symlink_to(target.name)
        head = self.commit("add symlink")

        with self.assertRaises(CHECK.CheckError):
            CHECK.changed_shell_files(self.repository, base, head)

    def test_changed_shell_files_includes_regular_file_after_type_change(self):
        self.write("target", "content\n")
        (self.repository / "changed.sh").symlink_to("target")
        base = self.commit("add symlink")
        (self.repository / "changed.sh").unlink()
        changed = self.write("changed.sh", "#!/usr/bin/env bash\necho changed\n")
        head = self.commit("replace symlink")

        self.assertEqual(
            CHECK.changed_shell_files(self.repository, base, head), [changed]
        )

    def test_changed_shell_files_scopes_to_directory(self):
        base = self.commit("initial")
        zcp_file = self.write("zcp/bin/run.sh", "#!/usr/bin/env bash\necho zcp\n")
        self.write("upstream/bin/run.sh", "#!/usr/bin/env bash\necho upstream\n")
        self.write("run.sh", "#!/usr/bin/env bash\necho root\n")
        head = self.commit("add shell files")

        self.assertEqual(
            CHECK.changed_shell_files(self.repository, base, head, "zcp"), [zcp_file]
        )
        for directory in ("run.sh", "zpc"):
            with self.subTest(directory=directory), self.assertRaises(CHECK.CheckError):
                CHECK.changed_shell_files(self.repository, base, head, directory)

    def test_changed_shell_files_rejects_invalid_directory(self):
        base = self.commit("initial")
        head = self.commit("unchanged")

        invalid_directories = (
            "/zcp",
            "../zcp",
            "zcp/../shell",
            "./zcp",
            "zcp//shell",
            "zcp\\shell",
        )
        for directory in invalid_directories:
            with self.subTest(directory=directory), self.assertRaises(CHECK.CheckError):
                CHECK.changed_shell_files(self.repository, base, head, directory)


class CheckExecutionTestCase(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.path = Path(self.directory.name) / "input with spaces.sh"
        self.path.write_text("#!/usr/bin/env bash\necho hello\n", encoding="utf-8")
        self.log = Path(self.directory.name) / "commands.log"

    def tearDown(self):
        self.directory.cleanup()

    def tool(self, name, exit_code=0):
        path = Path(self.directory.name) / name
        path.write_text(
            '#!/usr/bin/env bash\nprintf \'%s\\n\' "$*" >> "$TOOL_LOG"\nexit '
            f"{exit_code}\n",
            encoding="utf-8",
        )
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
        return str(path)

    def test_run_checks_passes_paths_without_executing_input(self):
        marker = Path(self.directory.name) / "executed"
        self.path.write_text(f"touch {marker}\n", encoding="utf-8")
        old_log = os.environ.get("TOOL_LOG")
        os.environ["TOOL_LOG"] = str(self.log)
        try:
            self.assertTrue(
                CHECK.run_checks(
                    [self.path], self.tool("shellcheck"), self.tool("shfmt")
                )
            )
        finally:
            if old_log is None:
                del os.environ["TOOL_LOG"]
            else:
                os.environ["TOOL_LOG"] = old_log

        self.assertFalse(marker.exists())
        self.assertIn("--norc --", self.log.read_text(encoding="utf-8"))

    def test_run_checks_reports_tool_failure(self):
        old_log = os.environ.get("TOOL_LOG")
        os.environ["TOOL_LOG"] = str(self.log)
        try:
            self.assertFalse(
                CHECK.run_checks(
                    [self.path], self.tool("shellcheck", 1), self.tool("shfmt")
                )
            )
        finally:
            if old_log is None:
                del os.environ["TOOL_LOG"]
            else:
                os.environ["TOOL_LOG"] = old_log


@unittest.skipUnless(
    shutil.which("shellcheck") and shutil.which("shfmt"), "shell tools are required"
)
class FixtureTestCase(unittest.TestCase):
    def test_bad_shellcheck_fixture_fails_shellcheck(self):
        fixture = Path(__file__).with_name("fixtures") / "bad-shellcheck.fixture"
        self.assertNotEqual(
            subprocess.run(
                ["shellcheck", "--norc", str(fixture)], check=False
            ).returncode,
            0,
        )

    def test_bad_shfmt_fixture_fails_shfmt(self):
        fixture = Path(__file__).with_name("fixtures") / "bad-shfmt.fixture"
        self.assertNotEqual(
            subprocess.run(["shfmt", "-d", str(fixture)], check=False).returncode, 0
        )


if __name__ == "__main__":
    unittest.main()
