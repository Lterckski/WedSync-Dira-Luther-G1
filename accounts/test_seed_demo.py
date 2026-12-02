"""PD4: the seed_demo command creates the demo accounts and sample budget, and is safe to rerun."""
import os
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.db.models import Sum
from django.test import TestCase

from accounts.models import Role, User
from budget.models import BudgetCategory, Expense
from weddings.models import MemberRole, Wedding, WeddingMember

DEMO_PASSWORD = "Demo-Wedding-Pass-2026"


def seed():
    with mock.patch.dict(os.environ, {"DEMO_PASSWORD": DEMO_PASSWORD}):
        call_command("seed_demo", stdout=StringIO())


class SeedDemoTests(TestCase):
    def test_creates_one_account_per_role_that_can_log_in(self):
        seed()
        for email, role in (("admin@wedsync.test", Role.ADMIN), ("couple@wedsync.test", Role.COUPLE),
                            ("coordinator@wedsync.test", Role.COORDINATOR), ("vendor@wedsync.test", Role.VENDOR)):
            with self.subTest(email=email):
                user = User.objects.get(email=email)
                self.assertEqual(user.role, role)
                self.assertTrue(self.client.login(username=email, password=DEMO_PASSWORD))
                self.client.logout()

    def test_creates_a_sample_wedding_budget(self):
        seed()
        wedding = Wedding.objects.get()
        self.assertGreater(wedding.wedding_date, wedding.created_at.date())
        self.assertEqual(
            set(WeddingMember.objects.filter(wedding=wedding).values_list("member_role", flat=True)),
            {MemberRole.COUPLE, MemberRole.COORDINATOR},
        )
        self.assertEqual(BudgetCategory.objects.filter(wedding=wedding).count(), 6)
        self.assertEqual(BudgetCategory.objects.get(wedding=wedding, name="Music").is_active, False)
        expenses = Expense.objects.filter(category__wedding=wedding)
        self.assertGreaterEqual(expenses.count(), 10)
        self.assertEqual({e.recorded_by.email for e in expenses}, {"couple@wedsync.test", "coordinator@wedsync.test"})
        photography = BudgetCategory.objects.get(wedding=wedding, name="Photography")
        spent = photography.expenses.aggregate(total=Sum("amount"))["total"]
        self.assertGreater(spent, photography.allocated_amount)  # one category over budget

    def test_running_twice_changes_nothing(self):
        seed()
        counts = (User.objects.count(), Wedding.objects.count(), WeddingMember.objects.count(),
                  BudgetCategory.objects.count(), Expense.objects.count())
        seed()
        self.assertEqual(counts, (User.objects.count(), Wedding.objects.count(), WeddingMember.objects.count(),
                                  BudgetCategory.objects.count(), Expense.objects.count()))

    def test_respects_a_category_reactivated_in_the_app(self):
        seed()
        BudgetCategory.objects.filter(name="Music").update(is_active=True)
        seed()
        self.assertTrue(BudgetCategory.objects.get(name="Music").is_active)

    def test_refuses_to_run_without_demo_password(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": ""}):
            with self.assertRaisesMessage(CommandError, "Set the DEMO_PASSWORD environment variable"):
                call_command("seed_demo", stdout=StringIO())
        self.assertFalse(User.objects.exists())

    def test_rejects_a_weak_demo_password(self):
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": "123"}):
            with self.assertRaisesMessage(CommandError, "DEMO_PASSWORD rejected"):
                call_command("seed_demo", stdout=StringIO())

    def test_build_mode_skips_quietly_without_demo_password(self):
        out = StringIO()
        with mock.patch.dict(os.environ, {"DEMO_PASSWORD": ""}):
            call_command("seed_demo", "--no-input", stdout=out)
        self.assertIn("skipped", out.getvalue())
        self.assertFalse(User.objects.exists())

