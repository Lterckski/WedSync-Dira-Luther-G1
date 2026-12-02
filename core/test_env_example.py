"""
.env.example must list every environment variable the project reads, so anyone
running WedSync knows what to set. This test fails as soon as code, build.sh or
render.yaml starts reading a variable that the file doesn't mention.
"""
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = Path(settings.BASE_DIR)
SKIP_DIRS = {".venv", "venv", "node_modules", "staticfiles", "migrations", ".git"}
PY_READS = re.compile(r"""(?:os\.environ\.get|os\.getenv|env_bool|env_list)\(\s*["']([A-Z][A-Z0-9_]+)["']|os\.environ\[["']([A-Z][A-Z0-9_]+)["']\]""")
YAML_KEYS = re.compile(r"-\s*key:\s*([A-Z][A-Z0-9_]+)")
SHELL_VARS = re.compile(r"\$\{?([A-Z][A-Z0-9_]+)")


def project_files(pattern):
    for path in BASE_DIR.rglob(pattern):
        if SKIP_DIRS.isdisjoint(path.relative_to(BASE_DIR).parts) and "test" not in path.name:
            yield path


def variables_read_by_the_project():
    found = set()
    for path in project_files("*.py"):
        for match in PY_READS.finditer(path.read_text()):
            found.add(match.group(1) or match.group(2))
    found |= set(YAML_KEYS.findall((BASE_DIR / "render.yaml").read_text()))
    found |= set(SHELL_VARS.findall((BASE_DIR / "build.sh").read_text()))
    return found


def variables_in_env_example():
    text = (BASE_DIR / ".env.example").read_text()
    # Counts both active lines (KEY=value) and documented, commented-out ones (# KEY=value)
    return set(re.findall(r"^#?\s*([A-Z][A-Z0-9_]+)=", text, re.MULTILINE))


class EnvExampleTests(SimpleTestCase):
    def test_every_variable_the_project_reads_is_in_env_example(self):
        missing = variables_read_by_the_project() - variables_in_env_example()
        self.assertFalse(missing, f"Add these to .env.example: {sorted(missing)}")

    def test_scan_finds_the_core_variables(self):
        # Guards the scanner itself: if it stopped finding anything, the test above would pass for nothing.
        self.assertTrue({"SECRET_KEY", "DEBUG", "DATABASE_URL", "ALLOWED_HOSTS"} <= variables_read_by_the_project())

    def test_env_example_holds_no_real_secrets(self):
        text = (BASE_DIR / ".env.example").read_text()
        self.assertIn("SECRET_KEY=change-me", text)
        for line in text.splitlines():
            if line.startswith("DATABASE_URL="):
                self.assertIn("localhost", line, "The active DATABASE_URL must be a local placeholder")

    def test_env_file_is_ignored_by_git(self):
        ignored = (BASE_DIR / ".gitignore").read_text().splitlines()
        self.assertIn(".env", [line.strip() for line in ignored])
