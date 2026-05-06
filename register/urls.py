"""Authentication routes reachable under `/webapps2026/register/`."""

from django.urls import path

from register.views import StaffAwareLoginView, StaffAwareLogoutView, register


urlpatterns = [
    path("signup/", register, name="register"),
    path("login/", StaffAwareLoginView.as_view(), name="login"),
    path("logout/", StaffAwareLogoutView.as_view(), name="logout"),
]
