import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "club_console_backend.settings")
django_application = get_asgi_application()

from .accounts.startup import StartupApplication  # noqa: E402
from .delivery import assemble_application  # noqa: E402

application = StartupApplication(assemble_application(django_application))
