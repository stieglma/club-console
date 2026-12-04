"""Administrative system changes only, never personal authentication history."""

SYSTEM_ACTIONS = frozenset(
    {
        "access.defaults_initialized",
        "account.created",
        "account.deleted",
        "account.updated",
        "account.memberships_changed",
        "account.technical_admin_changed",
        "account.password_recovery_issued",
        "account.setup_link_issued",
        "account.authenticator_reset",
        "group.configured",
        "group.deleted",
        "bootstrap.created",
        "bootstrap.login_disabled",
        "bootstrap.login_enabled",
        "operator.account_recovered",
    }
)
