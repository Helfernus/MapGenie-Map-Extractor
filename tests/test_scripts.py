import os
from pathlib import Path
import shutil
import subprocess
import unittest
import venv

from tests.support import TempCase


REPO = Path(__file__).resolve().parents[1]


@unittest.skipUnless(os.name == "nt", "Windows batch scripts")
class WindowsScriptTests(TempCase):
    def setUp(self):
        super().setUp()
        self.work = self.root / "project with spaces"
        self.work.mkdir()
        for name in ["setup_windows.bat", "run_gui.bat"]:
            shutil.copyfile(REPO / name, self.work / name)

    def run_script(self, name, *args, env=None):
        return subprocess.run(
            [os.environ.get("COMSPEC", "cmd.exe"), "/d", "/c", name, *args],
            cwd=self.work, env=env, input="", capture_output=True, text=True, timeout=60,
        )

    def test_missing_environment_reports_setup_instruction(self):
        result = self.run_script("run_gui.bat")
        self.assertEqual(result.returncode, 1)
        self.assertIn("setup_windows.bat", result.stdout)

    def test_missing_python_exits_without_installing(self):
        env = dict(os.environ, PATH=str(Path(os.environ["SystemRoot"]) / "System32"))
        result = self.run_script("setup_windows.bat", "--no-pause", env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Python 3.11 or newer was not found", result.stdout)
        self.assertFalse((self.work / ".venv").exists())

    def test_setup_propagates_install_failure_and_launcher_preserves_exit_code(self):
        # A real environment without pip guarantees installation fails without network access.
        venv.EnvBuilder(with_pip=False).create(self.work / ".venv")
        (self.work / "requirements.txt").write_text("")
        result = self.run_script("setup_windows.bat", "--no-pause")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Setup failed", result.stdout)
        (self.work / "gui.py").write_text("import sys\nprint('GUI stub executed')\nsys.exit(7)\n")
        result = self.run_script("run_gui.bat")
        self.assertEqual(result.returncode, 7)
        self.assertIn("GUI stub executed", result.stdout)

    def test_unknown_setup_argument_is_rejected(self):
        result = self.run_script("setup_windows.bat", "--unknown")
        self.assertEqual(result.returncode, 2)
        self.assertIn("Usage:", result.stdout)


@unittest.skipUnless(os.name != "nt" and shutil.which("sh"), "POSIX shell launcher")
class ShellScriptTests(TempCase):
    def test_venv_interpreter_arguments_cwd_and_exit_status(self):
        project = self.root / "project with spaces"
        interpreter = project / ".venv/bin/python"
        interpreter.parent.mkdir(parents=True)
        interpreter.write_text('#!/bin/sh\nprintf "%s\\n" "$PWD" "$@"\nexit 7\n')
        interpreter.chmod(0o755)
        shutil.copyfile(REPO / "run_gui.sh", project / "run_gui.sh")
        result = subprocess.run(["sh", str(project / "run_gui.sh"), "extra"], cwd=self.root, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stdout.splitlines(), [str(project), "gui.py", "extra"])

    def test_python3_fallback(self):
        interpreter = self.root / "python3"
        interpreter.write_text('#!/bin/sh\necho fallback\nexit 0\n')
        interpreter.chmod(0o755)
        shutil.copyfile(REPO / "run_gui.sh", self.root / "run_gui.sh")
        env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"])
        result = subprocess.run(["sh", str(self.root / "run_gui.sh")], env=env, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0)
        self.assertIn("fallback", result.stdout)
