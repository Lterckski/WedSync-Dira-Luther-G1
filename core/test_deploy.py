"""
Deployment checks (PD4): the production configuration passes Django's own
`check --deploy`, and render.yaml deploys from main against Supabase.
"""
import os
import subprocess
import sys
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

BASE_DIR = Path(settings.BASE_DIR)


class DeploymentConfigTests(SimpleTestCase):
    def test_production_settings_pass_check_deploy(self):
        env = {
            **os.environ,
            "DEBUG": "False",
            "SECRET_KEY": "x" * 60 + "-production-check-only",
            "DATABASE_URL": os.environ.get("DATABASE_URL", "postgres://u:p@localhost:5432/wedsync"),
        }
        result = subprocess.run(
            [sys.executable, "manage.py", "check", "--deploy", "--fail-level", "WARNING"],
            cwd=BASE_DIR, env=env, capture_output=True, text=True, timeout=120,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_render_blueprint_uses_supabase_gunicorn_and_main(self):
        blueprint = (BASE_DIR / "render.yaml").read_text()
        self.assertNotIn("databases:", blueprint)  # no Render database: Supabase is the database
        self.assertNotIn("fromDatabase", blueprint)
        self.assertIn("startCommand: gunicorn config.wsgi:application", blueprint)
        self.assertIn("branch: main", blueprint)
        self.assertIn('key: DEBUG\n        value: "False"', blueprint)

    def test_build_script_collects_static_files_and_migrates(self):
        build = (BASE_DIR / "build.sh").read_text()
        self.assertIn("collectstatic --no-input", build)
        self.assertIn("migrate --no-input", build)
        self.assertIn("seed_demo --no-input", build)  # free plan has no Shell, so the build seeds demo data
        self.assertNotIn("runserver", build)

    def test_build_script_seeds_demo_data_only_with_a_demo_password(self):
        build = (BASE_DIR / "build.sh").read_text()
        self.assertIn('if [ -n "${DEMO_PASSWORD:-}" ]; then', build)
        self.assertIn("python manage.py seed_demo", build)
