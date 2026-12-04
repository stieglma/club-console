"""Initialize only on ASGI lifespan.startup, after operator-run migrations."""

import asyncio
import logging

from django.db import close_old_connections

from .access import AccessDenied
from .bootstrap import BootstrapConfigurationError, initialize

logger = logging.getLogger(__name__)


class StartupApplication:
    def __init__(self, application):
        self.application = application

    async def __call__(self, scope, receive, send):
        if scope["type"] != "lifespan":
            return await self.application(scope, receive, send)
        while True:
            message = await receive()
            if message["type"] == "lifespan.startup":
                failure = None
                try:
                    await asyncio.to_thread(self.initialize)
                except BootstrapConfigurationError as error:
                    failure = str(error)  # Fixed messages owned by bootstrap.py.
                except AccessDenied:
                    failure = (
                        "Bootstrap disabling requires another usable "
                        "technical administrator"
                    )
                except Exception:
                    # No exception values: driver/file errors can contain credentials.
                    failure = (
                        "Check migrations, database availability, "
                        "and private file configuration"
                    )
                if failure:
                    logger.error("Authentication initialization failed: %s", failure)
                    await send({"type": "lifespan.startup.failed", "message": failure})
                    return
                await send({"type": "lifespan.startup.complete"})
            elif message["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return

    @staticmethod
    def initialize():
        close_old_connections()
        try:
            initialize()
        finally:
            close_old_connections()
