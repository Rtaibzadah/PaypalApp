

from django.urls import include, path


urlpatterns = [
    path("webapps2026/", include("payapp.urls")),
]
