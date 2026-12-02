#!/usr/bin/env bash
# Render build step: install, collect static files, migrate, create the first admin.
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
python manage.py ensure_admin --no-input
# Demo accounts and sample budget. Render's free plan has no Shell, so this runs on every
# deploy; it reuses existing records and never duplicates or deletes anything.
python manage.py seed_demo --no-input
