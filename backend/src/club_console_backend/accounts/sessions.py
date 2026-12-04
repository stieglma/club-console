"""Keep allauth's temporary enrollment secret encrypted in database sessions too."""

import logging

from allauth.mfa.totp.internal.auth import SECRET_SESSION_KEY
from cryptography.fernet import InvalidToken
from django.contrib.sessions.backends.db import SessionStore as DatabaseSessionStore

from .adapters import MFAAdapter

logger = logging.getLogger(__name__)


class SessionStore(DatabaseSessionStore):
    def encode(self, session_dict):
        stored = dict(session_dict)
        if SECRET_SESSION_KEY in stored:
            stored[SECRET_SESSION_KEY] = MFAAdapter().encrypt(
                stored[SECRET_SESSION_KEY]
            )
        return super().encode(stored)

    def decode(self, session_data):
        stored = super().decode(session_data)
        if SECRET_SESSION_KEY in stored:
            try:
                stored[SECRET_SESSION_KEY] = MFAAdapter().decrypt(
                    stored[SECRET_SESSION_KEY]
                )
            except InvalidToken, UnicodeError, TypeError, AttributeError:
                logger.warning("Invalidated an unreadable MFA enrollment session")
                return {}
        return stored
