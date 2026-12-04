"""Typed application endpoints; authentication primitives remain in allauth."""

from base64 import b64encode
from datetime import datetime, timedelta
from typing import Literal, cast

from allauth.account.internal.flows.login import record_authentication
from allauth.core import ratelimit
from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.password_validation import validate_password
from django.db import transaction
from django.http import HttpRequest
from django.utils import timezone
from ninja import Router, Schema
from pydantic import Field

from . import access
from .audit import SYSTEM_ACTIONS
from .bootstrap import remove_link, setup_url
from .catalogue import ROLES
from .grants import (
    consume_grant,
    issue_grant,
    issue_password_recovery,
    reset_authenticator,
)
from .models import GroupPolicy, GroupRole, SecurityAudit, SetupGrant, User
from .security import proved_factor, require_session

router = Router(tags=["Authentication"])
admin = Router(tags=["Administration"])


class ApplicationError(Schema):
    code: str


def responses(success):
    return {
        200: success,
        **{status: ApplicationError for status in (401, 403, 404, 409, 422, 429)},
    }


type SecurityNotice = Literal[
    "password_recovery", "authenticator_reset", "operator_recovery"
]


class SessionResponse(Schema):
    authenticated: bool
    admitted: bool = False
    step: str
    email: str = ""
    technical_admin: bool = False
    permissions: list[str] = Field(default_factory=list)
    totp_required: bool = True
    totp_enrolled: bool = False
    notice: SecurityNotice | None = None


def session_state(request: HttpRequest) -> SessionResponse:
    if not request.user.is_authenticated:
        from allauth.account.internal.stagekit import get_pending_stage

        return SessionResponse(
            authenticated=False,
            step="challenge_login" if get_pending_stage(request) else "login",
            totp_required=settings.AUTH_TOTP_REQUIRED,
        )
    user = cast(User, request.user)
    step = "ready"
    if user.password_change_required:
        step = "password"
    elif not access.totp_enrolled(user) and (
        settings.AUTH_TOTP_REQUIRED or user.state == User.State.PENDING
    ):
        step = "enroll_totp"
    elif not proved_factor(request):
        step = "challenge"
    elif user.state == User.State.PENDING:
        step = "recovery_codes" if access.totp_enrolled(user) else "finish"
    elif request.session.get("setup_grant"):
        step = "finish"
    admitted = step == "ready" and access.setup_complete(user)
    notice = (
        cast(SecurityNotice, user.recovery_notice) if user.recovery_notice else None
    )
    return SessionResponse(
        authenticated=True,
        admitted=admitted,
        step=step,
        email=user.email,
        technical_admin=user.is_technical_admin if admitted else False,
        permissions=sorted(access.permissions(user)) if admitted else [],
        totp_required=settings.AUTH_TOTP_REQUIRED,
        totp_enrolled=access.totp_enrolled(user),
        notice=notice,
    )


@router.get("/session", response=responses(SessionResponse))
def session(request: HttpRequest):
    return session_state(request)


class TokenInput(Schema):
    token: str = Field(min_length=32, max_length=128)


@router.post("/exchange", response=responses(SessionResponse))
def exchange(request: HttpRequest, payload: TokenInput):
    if not ratelimit.consume(
        request, action="setup_exchange", key="setup", raise_exception=False
    ):
        raise access.AccessDenied("rate_limited")
    user, purpose = consume_grant(payload.token)
    # This is deliberately not normal application admission.
    login(
        request,
        user,
        backend="club_console_backend.accounts.adapters.AuthenticationBackend",
    )
    request.session["security_version"] = user.security_version
    request.session["setup_grant"] = purpose
    request.session.set_expiry(timezone.now() + timedelta(minutes=15))
    return session_state(request)


class PasswordInput(Schema):
    password: str = Field(min_length=1, max_length=1024)


@router.post("/setup/password", response=responses(SessionResponse))
def setup_password(request: HttpRequest, payload: PasswordInput):
    if not request.user.is_authenticated or not request.session.get("setup_grant"):
        raise access.AccessDenied("setup_link_required")
    user = cast(User, request.user)
    if not user.password_change_required:
        raise access.AccessDenied("password_already_set")
    validate_password(payload.password, user=user)
    user.set_password(payload.password)
    user.password_change_required = False
    user.save(update_fields=["password", "password_change_required"])
    access.revoke_sessions(user)
    from django.contrib.auth import update_session_auth_hash

    update_session_auth_hash(request, user)
    request.session["security_version"] = user.security_version
    record_authentication(request, user, method="password", reauthenticated=True)
    return session_state(request)


class TotpSetupResponse(Schema):
    secret: str
    qr_code: str


@router.get("/setup/totp", response=responses(TotpSetupResponse))
def setup_totp(request: HttpRequest):
    from allauth.account.adapter import get_adapter as get_account_adapter
    from allauth.mfa.adapter import get_adapter
    from allauth.mfa.totp.internal.auth import get_totp_secret

    if not request.user.is_authenticated:
        raise access.AccessDenied("authentication_required")
    user = cast(User, request.user)
    if user.password_change_required or not user.has_usable_password():
        raise access.AccessDenied("password_setup_required")
    if access.totp_enrolled(user):
        raise access.AccessDenied("authenticator_already_enrolled")
    if get_account_adapter().is_reauthentication_required(app="mfa"):
        raise access.AccessDenied("reauthentication_required")
    adapter = get_adapter()
    secret = get_totp_secret()
    svg = adapter.build_totp_svg(adapter.build_totp_url(user, secret))
    return TotpSetupResponse(
        secret=secret,
        qr_code="data:image/svg+xml;base64," + b64encode(svg.encode()).decode(),
    )


class FinishInput(Schema):
    recovery_codes_saved: bool = False


@router.post("/setup/finish", response=responses(SessionResponse))
def finish(request: HttpRequest, payload: FinishInput):
    from allauth.mfa.models import Authenticator

    if not request.user.is_authenticated:
        raise access.AccessDenied("authentication_required")
    user = cast(User, request.user)
    if user.password_change_required or not user.has_usable_password():
        raise access.AccessDenied("password_setup_required")
    if settings.AUTH_TOTP_REQUIRED or access.totp_enrolled(user):
        if not access.totp_enrolled(user) or not proved_factor(request):
            raise access.AccessDenied("mfa_required")
        if user.state == User.State.PENDING and (
            not payload.recovery_codes_saved
            or not Authenticator.objects.filter(
                user=user, type="recovery_codes"
            ).exists()
        ):
            raise access.AccessDenied("recovery_codes_required")
    from allauth.mfa.totp.internal.auth import clear_totp_secret

    clear_totp_secret(request)
    user.state = User.State.ACTIVE
    user.recovery_notice = ""
    user.save(update_fields=["state", "recovery_notice"])
    request.session.pop("setup_grant", None)
    request.session.set_expiry(
        timezone.now() + timedelta(seconds=settings.SESSION_COOKIE_AGE)
    )
    if user.is_bootstrap:
        transaction.on_commit(remove_link, robust=True)
    return session_state(request)


class AccountResponse(Schema):
    id: int
    identity: str
    email: str
    state: str
    technical_admin: bool
    bootstrap: bool
    groups: list[int]


def account_data(user: User) -> AccountResponse:
    return AccountResponse(
        id=user.pk,
        identity=str(user.identity),
        email=user.email,
        state=user.state,
        technical_admin=user.is_technical_admin,
        bootstrap=user.is_bootstrap,
        groups=list(user.groups.values_list("pk", flat=True)),
    )


class AccountPage(Schema):
    count: int
    items: list[AccountResponse]


@admin.get("/accounts", response=responses(AccountPage))
def accounts(request: HttpRequest, offset: int = 0, limit: int = 25):
    require_session(request, "users.read")
    rows = User.objects.order_by("-id")
    return AccountPage(
        count=rows.count(),
        items=[
            account_data(user)
            for user in rows[max(0, offset) : max(0, offset) + min(100, max(1, limit))]
        ],
    )


class CreateAccountInput(Schema):
    email: str = Field(min_length=3, max_length=254)


class CreatedAccountResponse(AccountResponse):
    setup_link: str


@admin.post("/accounts", response=responses(CreatedAccountResponse))
def create_account(request: HttpRequest, payload: CreateAccountInput):
    actor = require_session(request, "users.write", recent=True)
    with transaction.atomic():
        access.access_lock()
        user = access.create_account(actor, payload.email)
        token = issue_grant(user, SetupGrant.Purpose.INITIAL)
        access.audit("account.setup_link_issued", actor, user)
    return CreatedAccountResponse(
        **account_data(user).model_dump(), setup_link=setup_url(token)
    )


class UpdateAccountInput(Schema):
    email: str | None = Field(default=None, max_length=254)
    active: bool | None = None


@admin.patch("/accounts/{account_id}", response=responses(AccountResponse))
def update_account(request: HttpRequest, account_id: int, payload: UpdateAccountInput):
    actor = require_session(request, "users.write", recent=True)
    return account_data(
        access.update_account(
            actor, account_id, email=payload.email, active=payload.active
        )
    )


class MembershipInput(Schema):
    groups: list[int] = Field(max_length=100)


@admin.put("/accounts/{account_id}/groups", response=responses(AccountResponse))
def memberships(request: HttpRequest, account_id: int, payload: MembershipInput):
    actor = require_session(request, "users.write", recent=True)
    return account_data(access.change_memberships(actor, account_id, payload.groups))


class LinkResponse(Schema):
    link: str
    expires_in_hours: int = 24
    notification_required: bool = True


def require_recovery_rate(request: HttpRequest, actor: User) -> None:
    if not ratelimit.consume(request, action="admin_recovery", user=actor):
        raise access.AccessDenied("rate_limited")


@admin.post(
    "/accounts/{account_id}/password-recovery", response=responses(LinkResponse)
)
def password_recovery(request: HttpRequest, account_id: int):
    actor = require_session(request, "users.write", recent=True)
    require_recovery_rate(request, actor)
    return LinkResponse(link=setup_url(issue_password_recovery(actor, account_id)))


class SuccessResponse(Schema):
    success: bool = True


@admin.delete("/accounts/{account_id}", response=responses(SuccessResponse))
def delete_account(request: HttpRequest, account_id: int):
    actor = require_session(request, "users.write", recent=True)
    access.delete_account(actor, account_id)
    return SuccessResponse()


@admin.post(
    "/accounts/{account_id}/authenticator-reset", response=responses(SuccessResponse)
)
def authenticator_reset(request: HttpRequest, account_id: int):
    actor = require_session(request, "users.write", recent=True)
    require_recovery_rate(request, actor)
    reset_authenticator(actor, account_id)
    return SuccessResponse()


class TechnicalInput(Schema):
    enabled: bool


@admin.put(
    "/accounts/{account_id}/technical-admin", response=responses(AccountResponse)
)
def technical_admin(request: HttpRequest, account_id: int, payload: TechnicalInput):
    actor = require_session(request, recent=True)
    return account_data(access.set_technical_admin(actor, account_id, payload.enabled))


class GroupResponse(Schema):
    id: int
    name: str
    roles: list[str]
    membership_management: str
    broad_delegation: bool


class RoleResponse(Schema):
    id: str
    permissions: list[str]


class GroupList(Schema):
    groups: list[GroupResponse]
    roles: list[RoleResponse]


def group_data(policy: GroupPolicy) -> GroupResponse:
    return GroupResponse(
        id=policy.group_id,
        name=policy.group.name,
        roles=list(
            GroupRole.objects.filter(policy=policy).values_list("role", flat=True)
        ),
        membership_management=policy.membership_management,
        broad_delegation=policy.can_manage_all_group_assignments,
    )


@admin.get("/groups", response=responses(GroupList))
def groups(request: HttpRequest):
    actor = require_session(request)
    if not ({"users.read", "access.read"} & access.permissions(actor)):
        raise access.AccessDenied()
    return GroupList(
        groups=[
            group_data(policy)
            for policy in GroupPolicy.objects.select_related("group").order_by(
                "group_id"
            )
        ],
        roles=[
            RoleResponse(id=role.id, permissions=sorted(role.permissions))
            for role in ROLES.values()
        ],
    )


class GroupInput(Schema):
    id: int | None = None
    name: str = Field(min_length=1, max_length=150)
    roles: list[str] = Field(max_length=100)
    membership_management: str
    broad_delegation: bool = False


@admin.post("/groups", response=responses(GroupResponse))
def configure_group(request: HttpRequest, payload: GroupInput):
    actor = require_session(request, recent=True)
    group = access.configure_group(
        actor,
        group_id=payload.id,
        name=payload.name,
        roles=payload.roles,
        membership_management=payload.membership_management,
        broad_delegation=payload.broad_delegation,
    )
    return group_data(GroupPolicy.objects.get(group=group))


@admin.delete("/groups/{group_id}", response=responses(SuccessResponse))
def delete_group(request: HttpRequest, group_id: int):
    actor = require_session(request, recent=True)
    access.delete_group(actor, group_id)
    return SuccessResponse()


class AuditResponse(Schema):
    id: int
    occurred_at: datetime
    actor_id: int | None
    target_id: int | None
    actor_identity: str | None = None
    target_identity: str | None = None
    action: str
    details: dict[str, object]
    actor_label: str | None
    target_label: str | None


class AuditPage(Schema):
    count: int
    items: list[AuditResponse]


@admin.get("/audit", response=responses(AuditPage))
def audit(request: HttpRequest, offset: int = 0, limit: int = 25):
    actor = require_session(request)
    access.require_technical(actor)
    rows = SecurityAudit.objects.filter(action__in=SYSTEM_ACTIONS).select_related(
        "actor", "target"
    )
    return AuditPage(
        count=rows.count(),
        items=[
            AuditResponse(
                id=row.pk,
                occurred_at=row.occurred_at,
                actor_id=row.actor_id,
                target_id=row.target_id,
                actor_identity=str(row.actor_identity) if row.actor_identity else None,
                target_identity=str(row.target_identity)
                if row.target_identity
                else None,
                action=row.action,
                details=row.details,
                actor_label=(row.actor.email or "Bootstrap") if row.actor else None,
                target_label=(row.target.email or "Bootstrap") if row.target else None,
            )
            for row in rows[max(0, offset) : max(0, offset) + min(100, max(1, limit))]
        ],
    )
