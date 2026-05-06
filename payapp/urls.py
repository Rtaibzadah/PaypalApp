"""Expose every HTML route plus the mandated FX REST entrypoint under `/webapps2026/`."""

from django.urls import include, path

from payapp import views


urlpatterns = [
    path("", views.home_redirect, name="home"),
    path("conversion/<str:c1>/<str:c2>/<str:amount>/", views.conversion_api, name="conversion"),
    path("dashboard/", views.user_home, name="user_home"),
    path("notifications/", views.notifications_list, name="notifications"),
    path("transactions/", views.transactions_list, name="transactions"),
    path("pay/", views.make_payment_view, name="make_payment"),
    path("pay/request/", views.payment_request_create, name="request_payment"),
    path(
        "pay/requests/<int:pk>/reject/",
        views.reject_payment_request,
        name="reject_payment_request",
    ),
    path("staff/", views.staff_home, name="staff_home"),
    path("staff/accounts/", views.staff_user_accounts, name="staff_users"),
    path("staff/payments/", views.staff_all_payments, name="staff_payments"),
    path("staff/admins/register/", views.staff_register_admin, name="staff_register_admin"),
    path("register/", include("register.urls")),
]
