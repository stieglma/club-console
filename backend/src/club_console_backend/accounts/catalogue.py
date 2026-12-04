"""Application-owned roles; Django model permissions are not application access."""

from dataclasses import dataclass
from typing import Literal

Permission = Literal[
    "profile.read",
    "profile.write",
    "members.read",
    "members.write",
    "finance.read",
    "finance.write",
    "minutes.read",
    "minutes.write",
    "users.read",
    "users.write",
    "access.read",
    "access.write",
    "club_settings.read",
    "club_settings.write_basic",
    "club_settings.write_finance",
    "club_settings.write_contributions",
]


@dataclass(frozen=True)
class Role:
    id: str
    permissions: frozenset[Permission]


def bundle(id: str, *permissions: Permission) -> Role:
    return Role(id, frozenset(permissions))


ROLES = {
    role.id: role
    for role in (
        bundle("own_profile_reader", "profile.read"),
        bundle("own_profile", "profile.read", "profile.write"),
        bundle("member_reader", "members.read"),
        bundle("member_administrator", "members.read", "members.write"),
        bundle("financial_reviewer", "finance.read"),
        bundle("financial_administrator", "finance.read", "finance.write"),
        bundle("minutes_reader", "minutes.read"),
        bundle("minutes_editor", "minutes.read", "minutes.write"),
        bundle("user_reader", "users.read"),
        bundle("user_administrator", "users.read", "users.write"),
        bundle("access_reader", "access.read"),
        bundle("configuration_reader", "club_settings.read"),
        bundle(
            "basic_configuration", "club_settings.read", "club_settings.write_basic"
        ),
        bundle(
            "financial_configuration",
            "club_settings.read",
            "club_settings.write_finance",
        ),
        bundle(
            "contribution_configuration",
            "club_settings.read",
            "club_settings.write_contributions",
        ),
    )
}
ALL_PERMISSIONS: frozenset[Permission] = frozenset(
    {permission for role in ROLES.values() for permission in role.permissions}
    | {"access.write"}
)


@dataclass(frozen=True)
class DefaultGroup:
    id: str
    name: str
    roles: tuple[str, ...]
    broad_delegation: bool = False


DEFAULT_GROUPS = (
    DefaultGroup("member", "Mitglied", ("own_profile",)),
    DefaultGroup(
        "board",
        "Vorstand",
        (
            "user_administrator",
            "basic_configuration",
            "minutes_reader",
            "financial_reviewer",
        ),
        broad_delegation=True,
    ),
    DefaultGroup(
        "treasurer",
        "Kassier",
        (
            "financial_administrator",
            "financial_configuration",
            "contribution_configuration",
        ),
    ),
    DefaultGroup("committee", "Ausschuss", ("minutes_reader",)),
    DefaultGroup("auditor", "Kassenprüfer", ("financial_reviewer",)),
    DefaultGroup(
        "member_administration", "Mitgliederverwaltung", ("member_administrator",)
    ),
)
