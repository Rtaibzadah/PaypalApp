"""
URLConf for webapps2026.

All interactive routes are mounted below /webapps2026/ per coursework requirements.
django.contrib.admin is intentionally omitted (assignment restriction).
"""

from django.urls import include, path


urlpatterns = [
    path("webapps2026/", include("payapp.urls")),
]
