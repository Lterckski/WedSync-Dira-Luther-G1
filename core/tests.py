"""
Error pages (PD3 hardening): with DEBUG off, every error shows a WedSync page,
never Django's debug or built-in pages, and the 500 page cannot itself crash.
"""
from unittest import mock

from django.test import Client, TestCase, override_settings
from django.urls import path, reverse

from config.urls import urlpatterns as project_urlpatterns
from weddings.tests import make_user


def boom(request):
    raise RuntimeError("Deliberate failure for the 500 page test")


# A test URLconf: the real project URLs plus one view that always fails.
urlpatterns = [path("boom/", boom), *project_urlpatterns]
handler400 = "core.views.bad_request"
handler403 = "core.views.permission_denied"
handler404 = "core.views.page_not_found"
handler500 = "core.views.server_error"


@override_settings(DEBUG=False, ROOT_URLCONF="core.tests")
class ErrorPageTests(TestCase):
    def setUp(self):
        self.client = Client(raise_request_exception=False)

    def assertNoDebugPage(self, response):
        for marker in (b"Traceback", b"DEBUG = True", b"Django tried these URL patterns", b"technical_500"):
            self.assertNotIn(marker, response.content)

    def test_unknown_url_shows_the_custom_404_page(self):
        response = self.client.get("/this-page-does-not-exist/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertContains(response, "We can't find that page", status_code=404)
        self.assertNoDebugPage(response)

    def test_non_numeric_and_huge_ids_are_404_not_a_crash(self):
        self.client.force_login(make_user("ana@example.com"))
        for url in ("/weddings/abc/", "/weddings/99999999999999999999/", "/weddings/99999999999999999999/budget/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404)
                self.assertNoDebugPage(response)

    def test_server_error_shows_the_custom_500_page(self):
        response = self.client.get("/boom/")
        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "WedSync hit a problem", status_code=500)
        self.assertNoDebugPage(response)

    def test_500_page_falls_back_to_plain_html_if_its_template_fails(self):
        with mock.patch("core.views.loader.get_template", side_effect=RuntimeError("template broken")):
            response = self.client.get("/boom/")
        self.assertEqual(response.status_code, 500)
        self.assertContains(response, "WedSync hit a problem", status_code=500)
        self.assertNoDebugPage(response)

    def test_missing_csrf_token_shows_the_custom_form_expired_page(self):
        client = Client(enforce_csrf_checks=True, raise_request_exception=False)
        response = client.post(reverse("accounts:login"), {"username": "ana@example.com", "password": "x"})
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403_csrf.html")
        self.assertContains(response, "This form has expired", status_code=403)
        self.assertNotContains(response, "CSRF verification failed", status_code=403)
