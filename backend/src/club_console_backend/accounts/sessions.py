"""Encrypt the complete DB-backed session, including allauth enrollment state.

No dependency on allauth's private session keys or temporary-secret format.
Unreadable/legacy sessions expire closed; credentials are never logged.
"""

from cryptography.fernet import InvalidToken
from django.contrib.sessions.backends.db import SessionStore as DatabaseSessionStore

from .adapters import MFAAdapter


class SessionStore(DatabaseSessionStore):
    def encode(self, session_dict):
        return MFAAdapter().encrypt(super().encode(session_dict))

    def decode(self, session_data):
        try:
            return super().decode(MFAAdapter().decrypt(session_data))
        except InvalidToken, UnicodeError, TypeError, AttributeError:
            return {}
