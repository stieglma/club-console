import uuid

from django.contrib.auth.models import AbstractUser, Group
from django.core.validators import RegexValidator
from django.db import models
from django.db.models.functions import Lower


class User(AbstractUser):
    """Local identity; technical administration is independent of Django staff."""

    class State(models.TextChoices):
        ACTIVE = "active", "Active"
        DISABLED = "disabled", "Disabled"

    REQUIRED_FIELDS = []

    username = models.CharField(
        max_length=150,
        unique=True,
        validators=[
            RegexValidator(
                r"\A[A-Za-z0-9_.-]+\Z",
                "Use ASCII letters, numbers, hyphens, underscores and periods only.",
            )
        ],
    )
    identity = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    state = models.CharField(max_length=8, choices=State.choices, default=State.ACTIVE)
    is_technical_admin = models.BooleanField(default=False)
    is_bootstrap = models.BooleanField(default=False, editable=False)
    bootstrap_login_disabled = models.BooleanField(default=False, editable=False)
    recovery_notice = models.CharField(max_length=32, default="", editable=False)
    password_change_required = models.BooleanField(default=True)
    security_version = models.PositiveBigIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("username"),
                name="account_username_ci_unique",
            ),
            models.UniqueConstraint(
                fields=["is_bootstrap"],
                condition=models.Q(is_bootstrap=True),
                name="one_bootstrap_account",
            ),
            models.CheckConstraint(
                condition=models.Q(username__regex=r"^[A-Za-z0-9_.-]+$"),
                name="account_username_ascii",
            ),
            models.CheckConstraint(
                condition=models.Q(is_staff=False, is_superuser=False),
                name="no_django_admin_privilege",
            ),
        ]


class GroupPolicy(models.Model):
    class Management(models.TextChoices):
        TECHNICAL = "technical", "Technical administrators only"
        USER_ADMIN = "user_admin", "User administrators"

    group = models.OneToOneField(Group, on_delete=models.CASCADE, related_name="policy")
    seed_id = models.CharField(max_length=64, unique=True, null=True, blank=True)
    membership_management = models.CharField(
        max_length=16, choices=Management.choices, default=Management.TECHNICAL
    )
    can_manage_all_group_assignments = models.BooleanField(default=False)


class GroupRole(models.Model):
    policy = models.ForeignKey(
        GroupPolicy, on_delete=models.CASCADE, related_name="roles"
    )
    role = models.CharField(max_length=64)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["policy", "role"], name="unique_group_role")
        ]


class SecurityAudit(models.Model):
    actor_identity = models.UUIDField(null=True, editable=False)
    target_identity = models.UUIDField(null=True, editable=False)
    occurred_at = models.DateTimeField(auto_now_add=True, db_index=True)
    actor = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name="actions"
    )
    target = models.ForeignKey(
        User, null=True, on_delete=models.SET_NULL, related_name="security_events"
    )
    action = models.CharField(max_length=64)
    # Only explicitly constructed, non-secret metadata belongs here.
    details = models.JSONField(default=dict)

    class Meta:
        ordering = ["-id"]


class AccessLock(models.Model):
    """Singleton row serializes access mutations, including last-admin checks."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    defaults_seeded = models.BooleanField(default=False)
