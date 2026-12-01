"""
Project Development 3 — hardening tests for the core feature (Budget & Expense Tracker).

One focused test per hardening requirement: valid input, invalid input, login
required, blocked access to another user's record (by changing the ID in the URL),
role checks, POST-only changes with confirmation, redirect after POST, CSRF tokens
and escaping of user input. The broader suite in budget/tests.py covers every
validation rule and every view for every role.
"""
import datetime
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from accounts.models import Role
from weddings.models import MemberRole, WeddingMember
from weddings.tests import make_user, make_wedding

from .models import BudgetCategory, Expense

TODAY = datetime.date.today()


class CoreFeatureHardeningTests(TestCase):
    """Two separate weddings, so every "another user's record" test uses a real record that exists."""

    @classmethod
    def setUpTestData(cls):
        # Ana's wedding, with her coordinator Carla
        cls.ana = make_user("ana@example.com", full_name="Ana Dela Cruz")
        cls.carla = make_user("carla@example.com", Role.COORDINATOR, "Carla Santos")
        cls.wedding = make_wedding(cls.ana)
        WeddingMember.objects.create(wedding=cls.wedding, user=cls.carla, member_role=MemberRole.COORDINATOR)
        cls.catering = BudgetCategory.objects.create(wedding=cls.wedding, name="Catering", allocated_amount=Decimal("50000.00"))
        cls.ana_expense = Expense.objects.create(
            category=cls.catering, recorded_by=cls.ana, description="Tasting", amount=Decimal("2000.00"), expense_date=TODAY,
        )
        # Bea's wedding: a different couple's records
        cls.bea = make_user("bea@example.com", full_name="Bea Lim")
        cls.other_wedding = make_wedding(cls.bea, title="Bea & Leo's Wedding")
        cls.other_category = BudgetCategory.objects.create(
            wedding=cls.other_wedding, name="Venue", allocated_amount=Decimal("80000.00")
        )
        cls.other_expense = Expense.objects.create(
            category=cls.other_category, recorded_by=cls.bea, description="Venue deposit",
            amount=Decimal("10000.00"), expense_date=TODAY,
        )
        cls.vince = make_user("vince@example.com", Role.VENDOR)

    def url(self, name, *args, wedding=None):
        return reverse(f"budget:{name}", args=[(wedding or self.wedding).pk, *args])

    def post_expense(self, **data):
        data.setdefault("category", self.catering.pk)
        data.setdefault("description", "Venue deposit")
        data.setdefault("amount", "15000")
        data.setdefault("expense_date", TODAY.isoformat())
        return self.client.post(self.url("expense_create"), data)

    # --- valid input ---------------------------------------------------------------------------

    def test_create_expense_valid_input_is_saved_and_redirects(self):
        self.client.force_login(self.ana)
        response = self.post_expense()
        self.assertRedirects(response, self.url("expense_list"))
        expense = Expense.objects.get(description="Venue deposit", category=self.catering)
        self.assertEqual((expense.amount, expense.recorded_by), (Decimal("15000.00"), self.ana))

    # --- invalid input -------------------------------------------------------------------------

    def test_create_expense_invalid_amounts_are_rejected(self):
        self.client.force_login(self.ana)
        before = Expense.objects.count()
        for amount, message in (
            ("0", "Enter an amount greater than 0."),
            ("-50", "Enter an amount greater than 0."),
            ("abc", "Enter an amount in numbers, like 12500 or 12,500.50."),
            ("10.555", "Use at most 2 decimal places, like 1500.50."),
            ("99999999999", "Enter an amount up to 9,999,999,999.99."),
        ):
            with self.subTest(amount=amount):
                response = self.post_expense(amount=amount)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.context["form"].errors["amount"], [message])
        self.assertEqual(Expense.objects.count(), before)

    def test_create_expense_future_date_is_rejected(self):
        self.client.force_login(self.ana)
        response = self.post_expense(expense_date=(TODAY + datetime.timedelta(days=1)).isoformat())
        self.assertEqual(response.status_code, 200)
        self.assertIn("expense_date", response.context["form"].errors)
        self.assertContains(response, "The expense wasn&#x27;t added.")

    def test_create_category_negative_allocation_is_rejected(self):
        self.client.force_login(self.ana)
        response = self.client.post(self.url("category_create"), {"name": "Flowers", "allocated_amount": "-1"})
        self.assertEqual(response.context["form"].errors["allocated_amount"], ["The allocated amount can't be negative. Use 0 or more."])
        self.assertFalse(BudgetCategory.objects.filter(name="Flowers").exists())

    # --- login required ------------------------------------------------------------------------

    def test_budget_pages_require_login(self):
        for url in (self.url("overview"), self.url("expense_list"), self.url("expense_create"),
                    self.url("expense_edit", self.ana_expense.pk), self.url("category_create")):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), f"{reverse('accounts:login')}?next={url}")

    # --- another user's record -----------------------------------------------------------------

    def test_cannot_open_another_couples_budget_by_changing_the_wedding_id(self):
        self.client.force_login(self.ana)
        self.assertEqual(self.client.get(self.url("overview", wedding=self.other_wedding)).status_code, 404)
        self.assertEqual(self.client.get(self.url("expense_list", wedding=self.other_wedding)).status_code, 404)

    def test_cannot_edit_or_delete_another_couples_expense_by_changing_the_id(self):
        self.client.force_login(self.ana)
        # The other couple's expense id, placed inside Ana's own wedding URL
        edit = self.url("expense_edit", self.other_expense.pk)
        delete = self.url("expense_delete", self.other_expense.pk)
        self.assertEqual(self.client.get(edit).status_code, 404)
        self.assertEqual(self.client.post(edit, {
            "category": self.catering.pk, "description": "Hijacked", "amount": "1", "expense_date": TODAY.isoformat(),
        }).status_code, 404)
        self.assertEqual(self.client.post(delete).status_code, 404)
        self.other_expense.refresh_from_db()
        self.assertEqual(self.other_expense.description, "Venue deposit")

    def test_cannot_move_an_expense_into_another_couples_category(self):
        self.client.force_login(self.ana)
        response = self.post_expense(category=self.other_category.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["form"].errors["category"], ["Choose one of this wedding's active categories."])
        self.assertFalse(self.other_category.expenses.filter(recorded_by=self.ana).exists())

    def test_coordinator_cannot_edit_the_couples_expense(self):
        self.client.force_login(self.carla)
        response = self.client.post(self.url("expense_edit", self.ana_expense.pk), {
            "category": self.catering.pk, "description": "Changed", "amount": "1", "expense_date": TODAY.isoformat(),
        })
        self.assertEqual(response.status_code, 403)
        self.ana_expense.refresh_from_db()
        self.assertEqual(self.ana_expense.description, "Tasting")

    # --- role checks in the view ---------------------------------------------------------------

    def test_vendor_is_blocked_in_the_view_even_with_a_direct_url(self):
        WeddingMember.objects.create(wedding=self.wedding, user=self.vince, member_role=MemberRole.VENDOR)
        self.client.force_login(self.vince)
        self.assertEqual(self.client.get(self.url("overview")).status_code, 403)
        self.assertEqual(self.post_expense().status_code, 403)
        self.assertFalse(Expense.objects.filter(recorded_by=self.vince).exists())

    # --- POST-only changes, confirmation, redirect after POST ----------------------------------

    def test_delete_asks_for_confirmation_and_get_changes_nothing(self):
        self.client.force_login(self.ana)
        delete = self.url("expense_delete", self.ana_expense.pk)
        response = self.client.get(delete)
        self.assertContains(response, "Delete")
        self.assertContains(response, 'method="post"')
        self.assertTrue(Expense.objects.filter(pk=self.ana_expense.pk).exists())
        self.assertRedirects(self.client.post(delete), self.url("expense_list"))
        self.assertFalse(Expense.objects.filter(pk=self.ana_expense.pk).exists())

    def test_toggle_active_accepts_post_only(self):
        self.client.force_login(self.ana)
        url = self.url("category_toggle_active", self.catering.pk)
        self.assertEqual(self.client.get(url).status_code, 405)
        self.catering.refresh_from_db()
        self.assertTrue(self.catering.is_active)

    def test_successful_post_redirects_so_a_refresh_cannot_submit_twice(self):
        self.client.force_login(self.ana)
        response = self.client.post(self.url("expense_create"), {
            "category": self.catering.pk, "description": "Photographer deposit", "amount": "5000",
            "expense_date": TODAY.isoformat(),
        }, follow=True)
        self.assertEqual(response.redirect_chain[0][1], 302)
        self.assertEqual(response.request["REQUEST_METHOD"], "GET")  # the page the user lands on is a GET
        self.assertEqual(Expense.objects.filter(description="Photographer deposit").count(), 1)

    # --- CSRF and escaping ---------------------------------------------------------------------

    def test_every_budget_form_carries_a_csrf_token(self):
        self.client.force_login(self.ana)
        for url in (self.url("expense_create"), self.url("expense_edit", self.ana_expense.pk),
                    self.url("category_create"), self.url("category_edit", self.catering.pk),
                    self.url("expense_delete", self.ana_expense.pk)):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), "csrfmiddlewaretoken")

    def test_user_input_is_escaped_not_rendered_as_html(self):
        self.client.force_login(self.ana)
        self.post_expense(description='<script>alert("x")</script>')
        response = self.client.get(self.url("expense_list"))
        self.assertNotContains(response, '<script>alert("x")</script>')
        self.assertContains(response, "&lt;script&gt;")
