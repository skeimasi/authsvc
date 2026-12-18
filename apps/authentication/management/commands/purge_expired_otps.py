from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.authentication.models import OTPChallenge


class Command(BaseCommand):
    help = "Delete OTP challenges that expired more than --days days ago (default 1). Run daily via cron."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=1)

    def handle(self, *args, **options):
        cutoff = timezone.now() - timedelta(days=options["days"])
        deleted, _ = OTPChallenge.objects.filter(expires_at__lt=cutoff).delete()
        self.stdout.write(f"Deleted {deleted} expired OTP challenge(s).")
