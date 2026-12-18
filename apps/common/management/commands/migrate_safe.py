"""Deployment-safe migrations.

1. waits for / verifies database connectivity,
2. refuses to run on conflicting migration graphs,
3. serialises concurrent runs with a PostgreSQL advisory lock (safe with several replicas),
4. applies pending migrations and reports failures clearly (non-zero exit status).

It never flushes, resets or drops data.
"""

import time

from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import OperationalError, connection
from django.db.migrations.executor import MigrationExecutor

ADVISORY_LOCK_ID = 7_265_001  # arbitrary constant, unique to this project's migrations


class Command(BaseCommand):
    help = "Check DB connectivity, then apply pending migrations safely (idempotent)."

    def add_arguments(self, parser):
        parser.add_argument("--wait", type=int, default=0, help="Seconds to wait for the database (default: 0).")
        parser.add_argument("--check", action="store_true", help="Only report pending migrations; exit 1 if any.")

    def handle(self, *args, **options):
        self._wait_for_database(options["wait"])

        if connection.vendor != "postgresql":
            raise CommandError("Only PostgreSQL is supported.")

        executor = MigrationExecutor(connection)
        conflicts = executor.loader.detect_conflicts()
        if conflicts:
            raise CommandError(f"Conflicting migrations detected (merge them first): {conflicts}")

        plan = executor.migration_plan(executor.loader.graph.leaf_nodes())
        if options["check"]:
            if plan:
                self.stdout.write(self.style.WARNING(f"{len(plan)} pending migration(s):"))
                for migration, _backwards in plan:
                    self.stdout.write(f"  - {migration}")
                raise SystemExit(1)
            self.stdout.write(self.style.SUCCESS("No pending migrations."))
            return

        self.stdout.write(f"{len(plan)} pending migration(s).")
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_lock(%s)", [ADVISORY_LOCK_ID])
        try:
            call_command("migrate", interactive=False, verbosity=1)
        except Exception as exc:
            raise CommandError(f"Migration failed: {exc}") from exc
        finally:
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_advisory_unlock(%s)", [ADVISORY_LOCK_ID])
            except Exception:  # connection may be gone after a failure; lock dies with the session
                pass
        self.stdout.write(self.style.SUCCESS("Database is up to date."))

    def _wait_for_database(self, wait_seconds: int) -> None:
        deadline = time.monotonic() + max(wait_seconds, 0)
        while True:
            try:
                connection.ensure_connection()
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
                self.stdout.write(self.style.SUCCESS("Database connection OK."))
                return
            except OperationalError as exc:
                if time.monotonic() >= deadline:
                    raise CommandError(f"Cannot connect to the database: {exc}") from exc
                self.stdout.write("Database not ready, retrying in 2s...")
                connection.close()
                time.sleep(2)
