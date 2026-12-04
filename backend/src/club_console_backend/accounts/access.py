"""Central group-only authorization and transactional administration services.

All access-changing operations share one database lock. Never authorize from a
browser-supplied permission list or a previous request's cached membership.
"""

import uuid
from collections.abc import Iterable

from django.conf import settings
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .catalogue import ALL_PERMISSIONS, DEFAULT_GROUPS, ROLES, Permission
from .models import AccessLock, GroupPolicy, GroupRole, SecurityAudit, SetupGrant, User


class AccessDenied(Exception):
    def __init__(self, code: str = "forbidden"):
        self.code = code
        super().__init__(code)


def access_lock() -> AccessLock:
    # The migration creates this row. Missing migrations must fail closed.
    return AccessLock.objects.select_for_update().get(pk=1)


def permissions(user: User) -> frozenset[Permission]:
    if user.is_technical_admin:
        return ALL_PERMISSIONS
    roles = GroupRole.objects.filter(policy__group__user=user).values_list(
        "role", flat=True
    )
    return frozenset(
        p for role in roles if role in ROLES for p in ROLES[role].permissions
    )


def group_permissions(group: Group) -> frozenset[Permission]:
    roles = GroupRole.objects.filter(policy__group=group).values_list("role", flat=True)
    return frozenset(
        p for role in roles if role in ROLES for p in ROLES[role].permissions
    )


def totp_enrolled(user: User) -> bool:
    from allauth.mfa.models import Authenticator

    return Authenticator.objects.filter(
        user=user, type=Authenticator.Type.TOTP
    ).exists()


def login_allowed(user: User) -> bool:
    return (
        user.is_active
        and user.state != User.State.DISABLED
        and not (
            user.is_bootstrap
            and (
                settings.DISABLE_DEFAULT_ADMIN_ACCOUNT or user.bootstrap_login_disabled
            )
        )
    )


def setup_complete(user: User) -> bool:
    return (
        user.state == User.State.ACTIVE
        and not user.password_change_required
        and user.has_usable_password()
        and (not settings.AUTH_TOTP_REQUIRED or totp_enrolled(user))
    )


def require_access(user: User, permission: Permission | None = None) -> None:
    if not login_allowed(user):
        raise AccessDenied("account_disabled")
    if not setup_complete(user):
        raise AccessDenied("setup_required")
    if permission and permission not in permissions(user):
        raise AccessDenied()


def require_technical(user: User) -> None:
    require_access(user)
    if not user.is_technical_admin:
        raise AccessDenied()


def audit(
    action: str,
    actor: User | None = None,
    target: User | None = None,
    **details: object,
) -> None:
    from .audit import SYSTEM_ACTIONS

    if action not in SYSTEM_ACTIONS:
        raise ValueError("Only administrative system changes may be audited")
    SecurityAudit.objects.create(
        action=action,
        actor=actor,
        target=target,
        actor_identity=actor.identity if actor else None,
        target_identity=target.identity if target else None,
        details=details,
    )


@transaction.atomic
def seed_defaults() -> None:
    lock = access_lock()
    if lock.defaults_seeded:
        return
    for default in DEFAULT_GROUPS:
        # Never adopt an unrelated group merely because its display name matches.
        if Group.objects.filter(name=default.name).exists():
            raise ValidationError("Default group name conflicts with an existing group")
        group = Group.objects.create(name=default.name)
        policy = GroupPolicy.objects.create(
            group=group,
            seed_id=default.id,
            membership_management=GroupPolicy.Management.USER_ADMIN,
            can_manage_all_group_assignments=default.broad_delegation,
        )
        GroupRole.objects.bulk_create(
            [GroupRole(policy=policy, role=role) for role in default.roles]
        )
    lock.defaults_seeded = True
    lock.save(update_fields=["defaults_seeded"])
    audit("access.defaults_initialized")


def locked_actor(actor: User, permission: Permission | None = None) -> User:
    current = User.objects.select_for_update().get(pk=actor.pk)
    if current.security_version != actor.security_version:
        raise AccessDenied("session_expired")
    require_access(current, permission)
    return current


def can_manage_sensitive(actor: User, target: User) -> None:
    require_access(actor, "users.write")
    if actor.is_technical_admin:
        return
    if target.is_technical_admin or not permissions(target) <= permissions(actor):
        raise AccessDenied("protected_account")
    # Broad assignment authority must not be obtainable through account takeover.
    if has_broad_delegation(target) and not has_broad_delegation(actor):
        raise AccessDenied("protected_account")


def has_broad_delegation(user: User) -> bool:
    return GroupPolicy.objects.filter(
        group__user=user, can_manage_all_group_assignments=True
    ).exists()


def ensure_other_admin(target: User) -> None:
    candidates = User.objects.filter(is_technical_admin=True).exclude(pk=target.pk)
    if not any(login_allowed(user) and setup_complete(user) for user in candidates):
        raise AccessDenied("last_technical_admin")


def revoke_sessions(user: User, *, revoke_grants: bool = True) -> None:
    if revoke_grants:
        SetupGrant.objects.filter(user=user, consumed_at=None, revoked_at=None).update(
            revoked_at=timezone.now()
        )
    User.objects.filter(pk=user.pk).update(security_version=F("security_version") + 1)
    user.refresh_from_db(fields=["security_version"])


@transaction.atomic
def create_account(actor: User, email: str) -> User:
    access_lock()
    actor = locked_actor(actor, "users.write")
    email = email.strip().lower()
    validate_email(email)
    user = User(email=email, username=str(uuid.uuid4()))
    user.set_unusable_password()
    user.save()
    audit("account.created", actor, user)
    return user


@transaction.atomic
def change_memberships(actor: User, target_id: int, group_ids: Iterable[int]) -> User:
    access_lock()
    actor = locked_actor(actor, "users.write")
    target = User.objects.get(pk=target_id)
    requested = set(group_ids)
    before = set(target.groups.values_list("pk", flat=True))
    changed = before ^ requested
    groups = list(Group.objects.filter(pk__in=changed))
    if len(groups) != len(changed):
        raise ValidationError("Unknown group")
    if not actor.is_technical_admin:
        if target.is_technical_admin:
            raise AccessDenied("protected_account")
        actor_permissions = permissions(actor)
        broad = has_broad_delegation(actor)
        before_permissions = permissions(target)
        for group in groups:
            policy = GroupPolicy.objects.filter(group=group).first()
            if (
                not policy
                or policy.membership_management != GroupPolicy.Management.USER_ADMIN
            ):
                raise AccessDenied("protected_group")
            if not broad and (
                not group_permissions(group) <= actor_permissions
                or policy.can_manage_all_group_assignments
            ):
                raise AccessDenied("delegation_ceiling")
        if actor.pk == target.pk:
            # Even redundant self-additions of new groups are forbidden: future
            # changes to that group must not become an indirect self-grant.
            if requested - before:
                raise AccessDenied("self_elevation")
            after_permissions = frozenset(
                p
                for group in target.groups.filter(pk__in=requested)
                for p in group_permissions(group)
            )
            if not after_permissions <= before_permissions:
                raise AccessDenied("self_elevation")
    before_names = sorted(
        Group.objects.filter(pk__in=before).values_list("name", flat=True)
    )
    target.groups.set(Group.objects.filter(pk__in=requested))
    audit(
        "account.memberships_changed",
        actor,
        target,
        before=sorted(before),
        after=sorted(requested),
        before_names=before_names,
        after_names=sorted(target.groups.values_list("name", flat=True)),
    )
    return target


@transaction.atomic
def update_account(
    actor: User, target_id: int, *, email: str | None = None, active: bool | None = None
) -> User:
    access_lock()
    actor = locked_actor(actor, "users.write")
    target = User.objects.get(pk=target_id)
    can_manage_sensitive(actor, target)
    before = {"state": target.state, "active": bool(target.is_active)}
    if active is False:
        if target.is_bootstrap:
            raise AccessDenied("bootstrap_operator_only")
        if target.is_technical_admin:
            ensure_other_admin(target)
        target.state = User.State.DISABLED
        User.objects.filter(pk=target.pk).update(is_active=False)
        target.refresh_from_db(fields=["is_active"])
        revoke_sessions(target)
    elif active is True:
        User.objects.filter(pk=target.pk).update(is_active=True)
        target.refresh_from_db(fields=["is_active"])
        target.state = (
            User.State.PENDING if target.password_change_required else User.State.ACTIVE
        )
    if email is not None:
        email = email.strip().lower()
        validate_email(email)
        target.email = email
        from allauth.account.models import EmailAddress

        EmailAddress.objects.filter(user=target).delete()
        EmailAddress.objects.create(
            user=target, email=email, primary=True, verified=False
        )
        revoke_sessions(target)
    target.save()
    audit(
        "account.updated",
        actor,
        target,
        email_changed=email is not None,
        before=before,
        after={"state": target.state, "active": bool(target.is_active)},
    )
    return target


@transaction.atomic
def delete_account(actor: User, target_id: int) -> None:
    access_lock()
    actor = locked_actor(actor, "users.write")
    target = User.objects.get(pk=target_id)
    can_manage_sensitive(actor, target)
    if target.is_bootstrap:
        raise AccessDenied("bootstrap_operator_only")
    if target.is_technical_admin:
        ensure_other_admin(target)
    audit("account.deleted", actor, target, identity=str(target.identity))
    target.delete()


@transaction.atomic
def set_technical_admin(actor: User, target_id: int, enabled: bool) -> User:
    access_lock()
    actor = locked_actor(actor)
    require_technical(actor)
    target = User.objects.get(pk=target_id)
    if target.is_bootstrap:
        raise AccessDenied("bootstrap_operator_only")
    if not enabled and target.is_technical_admin:
        ensure_other_admin(target)
    before = target.is_technical_admin
    target.is_technical_admin = enabled
    target.save(update_fields=["is_technical_admin"])
    audit(
        "account.technical_admin_changed", actor, target, before=before, after=enabled
    )
    return target


def group_state(group: Group) -> dict[str, object]:
    policy = GroupPolicy.objects.filter(group=group).first()
    return {
        "name": group.name,
        "roles": sorted(
            GroupRole.objects.filter(policy__group=group).values_list("role", flat=True)
        ),
        "membership_management": policy.membership_management
        if policy
        else "technical",
        "broad_delegation": policy.can_manage_all_group_assignments
        if policy
        else False,
    }


@transaction.atomic
def configure_group(
    actor: User,
    *,
    group_id: int | None,
    name: str,
    roles: list[str],
    membership_management: str,
    broad_delegation: bool,
) -> Group:
    access_lock()
    actor = locked_actor(actor)
    require_technical(actor)
    if not name.strip() or len(name) > 150:
        raise ValidationError("Invalid group name")
    if (
        set(roles) - ROLES.keys()
        or membership_management not in GroupPolicy.Management.values
    ):
        raise ValidationError("Invalid group policy")
    group = (
        Group.objects.get(pk=group_id) if group_id else Group.objects.create(name=name)
    )
    before = group_state(group) if group_id else None
    group.name = name
    group.save(update_fields=["name"])
    policy, _ = GroupPolicy.objects.get_or_create(group=group)
    policy.membership_management = membership_management
    policy.can_manage_all_group_assignments = broad_delegation
    policy.save()
    GroupRole.objects.filter(policy=policy).delete()
    GroupRole.objects.bulk_create(
        [GroupRole(policy=policy, role=role) for role in set(roles)]
    )
    audit(
        "group.configured",
        actor,
        group_id=group.pk,
        before=before,
        after=group_state(group),
    )
    return group


@transaction.atomic
def delete_group(actor: User, group_id: int) -> None:
    access_lock()
    actor = locked_actor(actor)
    require_technical(actor)
    group = Group.objects.get(pk=group_id)
    audit("group.deleted", actor, group_id=group.pk, before=group_state(group))
    group.delete()
