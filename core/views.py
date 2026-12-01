import logging

from django.http import HttpResponseServerError
from django.shortcuts import render
from django.template import loader

logger = logging.getLogger(__name__)

# Last-resort page, used only if the styled 500 template itself can't be rendered
# (for example when the database is down). Plain HTML: no template, no database.
FALLBACK_500 = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Server error · WedSync</title></head>
<body style="font-family:system-ui,sans-serif;max-width:32rem;margin:4rem auto;padding:0 1rem;color:#1a1a1a">
<p style="color:#a4161a;font-size:2rem;margin:0">500</p>
<h1>WedSync hit a problem</h1>
<p>Your last action may not have been saved. Wait a moment, then try again.</p>
<p><a href="/">Go to the home page</a></p>
</body></html>"""


def home(request):
    return render(request, "core/home.html")


def bad_request(request, exception=None):
    return render(request, "400.html", status=400)


def permission_denied(request, exception=None):
    return render(request, "403.html", status=403)


def csrf_failure(request, reason=""):
    """Replaces Django's built-in CSRF error page (settings.CSRF_FAILURE_VIEW)."""
    return render(request, "403_csrf.html", status=403)


def page_not_found(request, exception=None):
    return render(request, "404.html", status=404)


def server_error(request):
    """
    The 500 page is rendered without context processors (no request, no database
    queries), because the error that brought us here may be the database itself.
    If even that fails, a plain HTML page is returned instead of a crash.
    """
    try:
        return HttpResponseServerError(loader.get_template("500.html").render({}))
    except Exception:  # noqa: BLE001 — the error page must never raise
        logger.exception("The 500 page template could not be rendered.")
        return HttpResponseServerError(FALLBACK_500)
