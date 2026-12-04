from django.urls import include, path, re_path

from .api import api
from .delivery import frontend_index

urlpatterns = [
    path("_allauth/", include("allauth.headless.urls")),
    path("api/", api.urls),
    re_path(r"^(?P<route>.*)$", frontend_index),
]
