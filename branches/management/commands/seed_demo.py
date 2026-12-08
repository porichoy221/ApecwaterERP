from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from accounts.models import User
from branches.models import Branch

DEMO_PASSWORD = 'ChangeMe123!'  # DEMO ONLY - never use in production


class Command(BaseCommand):
    help = "Create demo branches and demo users (development only)."

    def handle(self, *args, **options):
        # Safety: demo users share a published password, so they must never
        # exist on a real (production) database. DEBUG is off in production.
        if not settings.DEBUG:
            raise CommandError(
                "seed_demo only runs when DJANGO_DEBUG=1 (development). "
                "Never load demo data on a production database."
            )
        head, _ = Branch.objects.get_or_create(
            code='HB', defaults={'name': 'Head Branch', 'is_head': True})
        sb1, _ = Branch.objects.get_or_create(code='SB1', defaults={'name': 'Sub-branch 1'})
        sb2, _ = Branch.objects.get_or_create(code='SB2', defaults={'name': 'Sub-branch 2'})

        users = [
            ('owner', User.Role.OWNER, None),
            ('manager_hb', User.Role.MANAGER, head),
            ('accountant_hb', User.Role.ACCOUNTANT, head),
            ('salesman_hb', User.Role.SALESMAN, head),
            ('salesman_sb1', User.Role.SALESMAN, sb1),
            ('salesman_sb2', User.Role.SALESMAN, sb2),
        ]
        for username, role, branch in users:
            user, created = User.objects.get_or_create(
                username=username, defaults={'role': role, 'branch': branch})
            if created:
                user.set_password(DEMO_PASSWORD)
                user.save()
        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready. Demo users share the password: {DEMO_PASSWORD}"))
