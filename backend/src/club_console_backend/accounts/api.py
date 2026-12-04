"""Typed application endpoints; authentication primitives remain in allauth."""

from datetime import datetime
from typing import Literal, cast

from allauth.core import ratelimit
from django.conf import settings
from django.http import HttpRequest
from ninja import Router, Schema
from pydantic import Field

from . import access
from .audit import SYSTEM_ACTIONS
from .catalogue import ROLES
from .credentials import issue_password_recovery, reset_authenticator
from .models import GroupPolicy, GroupRole, SecurityAudit, User
from .security import require_session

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
    username: str = ""
    technical_admin: bool = False
    permissions: list[str] = Field(default_factory=list)
    totp_required: bool = True
    totp_enrolled: bool = False
    notice: SecurityNotice | None = None


def session_state(request: HttpRequest) -> SessionResponse:
    if not request.user.is_authenticated:
        return SessionResponse(
            authenticated=False,
            step="login",
            totp_required=settings.AUTH_TOTP_REQUIRED,
        )
    user = cast(User, request.user)
    step = "ready"
    if user.password_change_required:
        step = "password"
    elif settings.AUTH_TOTP_REQUIRED and not access.totp_enrolled(user):
        step = "enroll_totp"
    admitted = step == "ready" and access.setup_complete(user)
    notice = (
        cast(SecurityNotice, user.recovery_notice) if user.recovery_notice else None
    )
    return SessionResponse(
        authenticated=True,
        admitted=admitted,
        step=step,
        username=user.username,
        technical_admin=user.is_technical_admin if admitted else False,
        permissions=sorted(access.permissions(user)) if admitted else [],
        totp_required=settings.AUTH_TOTP_REQUIRED,
        totp_enrolled=access.totp_enrolled(user),
        notice=notice,
    )


@router.get("/session", response=responses(SessionResponse), auth=None)
def session(request: HttpRequest):
    return session_state(request)


class AccountResponse(Schema):
    id: int
    identity: str
    username: str
    state: str
    technical_admin: bool
    bootstrap: bool
    groups: list[int]


def account_data(user: User) -> AccountResponse:
    return AccountResponse(
        id=user.pk,
        identity=str(user.identity),
        username=user.username,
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
    username: str = Field(min_length=1, max_length=150, pattern=r"^[A-Za-z0-9_.-]+$")


class CreatedAccountResponse(AccountResponse):
    temporary_password: str


@admin.post("/accounts", response=responses(CreatedAccountResponse))
def create_account(request: HttpRequest, payload: CreateAccountInput):
    actor = require_session(request, "users.write", recent=True)
    user, password = access.create_account(actor, payload.username)
    return CreatedAccountResponse(
        **account_data(user).model_dump(), temporary_password=password
    )


class UpdateAccountInput(Schema):
    username: str | None = Field(
        default=None, min_length=1, max_length=150, pattern=r"^[A-Za-z0-9_.-]+$"
    )
    active: bool | None = None


@admin.patch("/accounts/{account_id}", response=responses(AccountResponse))
def update_account(request: HttpRequest, account_id: int, payload: UpdateAccountInput):
    actor = require_session(request, "users.write", recent=True)
    return account_data(
        access.update_account(
            actor, account_id, username=payload.username, active=payload.active
        )
    )


class MembershipInput(Schema):
    groups: list[int] = Field(max_length=100)


@admin.put("/accounts/{account_id}/groups", response=responses(AccountResponse))
def memberships(request: HttpRequest, account_id: int, payload: MembershipInput):
    actor = require_session(request, "users.write", recent=True)
    return account_data(access.change_memberships(actor, account_id, payload.groups))


class TemporaryPasswordResponse(Schema):
    temporary_password: str
    notification_required: bool = True


def require_recovery_rate(request: HttpRequest, actor: User) -> None:
    if not ratelimit.consume(request, action="admin_recovery", user=actor):
        raise access.AccessDenied("rate_limited")


@admin.post(
    "/accounts/{account_id}/password-recovery",
    response=responses(TemporaryPasswordResponse),
)
def password_recovery(request: HttpRequest, account_id: int):
    actor = require_session(request, "users.write", recent=True)
    require_recovery_rate(request, actor)
    return TemporaryPasswordResponse(
        temporary_password=issue_password_recovery(actor, account_id)
    )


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
                actor_label=row.actor.username if row.actor else None,
                target_label=row.target.username if row.target else None,
            )
            for row in rows[max(0, offset) : max(0, offset) + min(100, max(1, limit))]
        ],
    )
