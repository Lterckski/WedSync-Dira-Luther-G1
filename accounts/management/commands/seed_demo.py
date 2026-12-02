import datetime
import os
from decimal import Decimal

from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import Role, User
from budget.models import BudgetCategory, Expense
from weddings.models import MemberRole, Wedding, WeddingMember

DEMO_ACCOUNTS = [
    ("admin@wedsync.test", "Demo Administrator", Role.ADMIN),
    ("couple@wedsync.test", "Ana Dela Cruz", Role.COUPLE),
    ("coordinator@wedsync.test", "Carla Santos", Role.COORDINATOR),
    ("vendor@wedsync.test", "Vince Ramos", Role.VENDOR),
]

# name, allocated amount (PHP)
CATEGORIES = [
    ("Venue", "180000"),
    ("Catering", "150000"),
    ("Photography", "60000"),
    ("Attire", "45000"),
    ("Flowers", "25000"),
    ("Music", "20000"),
]

# category, description, amount, days ago, recorded by ("couple" or "coordinator")
EXPENSES = [
    ("Venue", "Venue reservation fee", "50000", 60, "couple"),
    ("Venue", "Venue second payment", "80000", 20, "couple"),
    ("Catering", "Food tasting for two", "3500", 45, "couple"),
    ("Catering", "Catering down payment", "75000", 30, "coordinator"),
    ("Photography", "Photo and video package deposit", "30000", 40, "couple"),
    ("Photography", "Pre-nup shoot", "18000", 25, "couple"),
    ("Photography", "Same-day edit video add-on", "15000", 10, "coordinator"),
    ("Attire", "Wedding gown fitting deposit", "20000", 35, "couple"),
    ("Attire", "Barong tailoring", "8500", 15, "couple"),
    ("Flowers", "Bridal bouquet sample", "2500", 12, "coordinator"),
    ("Music", "String quartet reservation", "5000", 22, "coordinator"),
]
# Photography: 63,000 spent of 60,000 allocated → one category over budget.
INACTIVE_CATEGORY = "Music"  # switched to a family-provided playlist


class Command(BaseCommand):
    help = (
        "Create one demo account per role and a sample wedding with a budget, for demonstrating WedSync. "
        "Safe to run more than once: existing records are reused, never duplicated or deleted. "
        "The demo password is read from the DEMO_PASSWORD environment variable."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--no-input", action="store_true",
            help="For the deploy build: skip quietly instead of failing when DEMO_PASSWORD isn't set.",
        )

    def handle(self, *args, **options):
        password = os.environ.get("DEMO_PASSWORD", "")
        if not password and options["no_input"]:
            self.stdout.write("seed_demo: DEMO_PASSWORD not set — skipped.")
            return
        if not password:
            raise CommandError("Set the DEMO_PASSWORD environment variable to a test-only password, then run seed_demo again.")
        try:
            password_validation.validate_password(password, User(email="couple@wedsync.test", full_name="Ana Dela Cruz"))
        except ValidationError as error:
            raise CommandError("DEMO_PASSWORD rejected: " + " ".join(error.messages))

        with transaction.atomic():
            users = {}
            for email, full_name, role in DEMO_ACCOUNTS:
                user = User.objects.filter(email__iexact=email).first()
                if user is None:
                    if role == Role.ADMIN:
                        user = User.objects.create_admin(email=email, password=password, full_name=full_name)
                    else:
                        user = User.objects.create_user(email=email, password=password, full_name=full_name, role=role)
                    self.stdout.write(f"seed_demo: created {role.label.lower()} {email}")
                users[role] = user

            couple, coordinator = users[Role.COUPLE], users[Role.COORDINATOR]
            membership = WeddingMember.objects.filter(user=couple, member_role=MemberRole.COUPLE).select_related("wedding").first()
            if membership:
                wedding = membership.wedding
            else:
                wedding = Wedding.objects.create(
                    title="Ana & Marco's Wedding",
                    wedding_date=datetime.date.today() + datetime.timedelta(days=180),
                    venue="Shrine of Our Lady of Fatima, Cebu City",
                )
                WeddingMember.objects.create(wedding=wedding, user=couple, member_role=MemberRole.COUPLE)
                self.stdout.write(f"seed_demo: created wedding \"{wedding.title}\" (event code {wedding.event_code})")
            WeddingMember.objects.get_or_create(
                wedding=wedding, user=coordinator, defaults={"member_role": MemberRole.COORDINATOR}
            )

            categories, new_categories = {}, set()
            for name, allocated in CATEGORIES:
                categories[name], created = BudgetCategory.objects.get_or_create(
                    wedding=wedding, name=name, defaults={"allocated_amount": Decimal(allocated)}
                )
                if created:
                    new_categories.add(name)
            recorders = {"couple": couple, "coordinator": coordinator}
            today = datetime.date.today()
            for category, description, amount, days_ago, recorder in EXPENSES:
                Expense.objects.get_or_create(
                    category=categories[category], description=description,
                    defaults={
                        "amount": Decimal(amount),
                        "expense_date": today - datetime.timedelta(days=days_ago),
                        "recorded_by": recorders[recorder],
                    },
                )
            if INACTIVE_CATEGORY in new_categories:
                # Deactivated only when first created, so a later reactivation in the app is respected.
                BudgetCategory.objects.filter(pk=categories[INACTIVE_CATEGORY].pk).update(is_active=False)

        self.stdout.write(self.style.SUCCESS(
            f"seed_demo: ready. Wedding \"{wedding.title}\", event code {wedding.event_code}, "
            f"{len(CATEGORIES)} categories, {Expense.objects.filter(category__wedding=wedding).count()} expenses."
        ))
