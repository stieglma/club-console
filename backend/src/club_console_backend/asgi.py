import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "club_console_backend.settings")
django_application = get_asgi_application()

from .delivery import assemble_application  # noqa: E402

application = assemble_application(django_application)
