"""Exercise both original-schema upgrades and already-applied PR iterations."""

import pytest
from django.contrib.auth.hashers import make_password
from django.db import connection
from django.db.migrations.executor import MigrationExecutor

from club_console_backend.accounts.models import User

pytestmark = pytest.mark.django_db(transaction=True)
LATEST = ("accounts", "0007_remove_setupgrant_user_and_more")
ORIGINAL = ("accounts", "0001_initial")
PREVIOUS = ("accounts", "0006_audit_identities_grant_delivery")


def migrate(target):
    executor = MigrationExecutor(connection)
    executor.migrate([target])
    return executor.loader.project_state([target]).apps.get_model("accounts", "User")


def test_original_schema_upgrade_needs_no_email_and_ignores_duplicate_unused_emails():
    Legacy = migrate(ORIGINAL)
    try:
        password = make_password("public-migration-fixture")
        first = Legacy.objects.create(
            username="Legacy.User", email="", password=password
        )
        Legacy.objects.create(
            username="other", email="unused@example.org", password=password
        )
        Legacy.objects.create(
            username="another", email="unused@example.org", password=password
        )
        migrate(LATEST)
        migrated = User.objects.get(pk=first.pk)
        assert migrated.username == "Legacy.User"
        assert migrated.email == ""
        assert migrated.password == password
        assert migrated.password_change_required
        assert migrated.state == User.State.ACTIVE
        assert User.objects.count() == 3
        assert User.objects.values("identity").distinct().count() == 3
    finally:
        migrate(LATEST)


def test_upgrade_removes_email_constraints_from_already_applied_old_iteration():
    Legacy = migrate(PREVIOUS)
    try:
        Legacy.objects.create(
            username="Legacy.User", email="unused@example.org", state="pending"
        )
        with connection.cursor() as cursor:
            cursor.execute(
                "ALTER TABLE accounts_user ADD CONSTRAINT "
                "ordinary_account_requires_email CHECK (is_bootstrap OR email <> '')"
            )
            cursor.execute(
                "CREATE UNIQUE INDEX account_email_ci_unique ON accounts_user "
                "(LOWER(email)) WHERE email <> ''"
            )
        migrate(LATEST)
        assert User.objects.get(username="Legacy.User").state == User.State.ACTIVE
        User.objects.create(username="without-email")
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT 1 FROM pg_indexes WHERE indexname = 'account_email_ci_unique'"
            )
            assert cursor.fetchone() is None
    finally:
        migrate(LATEST)


@pytest.mark.parametrize(
    "names", [("Mixed", "mixed"), ("invalid@example.org", "unchanged-account")]
)
def test_real_migration_stops_without_merging_or_logging_conflicting_identities(names):
    Legacy = migrate(PREVIOUS)
    try:
        first = Legacy.objects.create(username=names[0])
        second = Legacy.objects.create(username=names[1])
        with pytest.raises(RuntimeError) as error:
            migrate(LATEST)
        assert "operator correction" in str(error.value)
        assert names[0] not in str(error.value)
        assert names[1] not in str(error.value)
        assert Legacy.objects.count() == 2
        assert set(Legacy.objects.values_list("pk", flat=True)) == {first.pk, second.pk}
    finally:
        # Explicit test-operator correction, never an automatic merge/rename.
        for index, row in enumerate(Legacy.objects.order_by("pk")):
            Legacy.objects.filter(pk=row.pk).update(username=f"corrected-{index}")
        migrate(LATEST)
