"""Authentication views (registration, login, logout) without django.contrib.admin."""

from decimal import Decimal

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.views import LoginView, LogoutView
from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_http_methods

from payapp.models import Account
from payapp.services import convert_for_business_logic

from register.forms import RegistrationForm, StyledAuthenticationForm


class StaffAwareLoginView(LoginView):
    template_name = "register/login.html"
    redirect_authenticated_user = True
    authentication_form = StyledAuthenticationForm


class StaffAwareLogoutView(LogoutView):
    next_page = settings.LOGOUT_REDIRECT_URL
    http_method_names = ["get", "post", "options", "head"]


@require_http_methods(["GET", "POST"])
def register(request: HttpRequest) -> HttpResponse:
    if request.user.is_authenticated:
        return redirect(settings.LOGIN_REDIRECT_URL)

    form = RegistrationForm()

    if request.method == "POST":
        form = RegistrationForm(request.POST)

        if form.is_valid():
            currency = form.cleaned_data["currency"]

            try:
                opening = convert_for_business_logic("GBP", currency, Decimal("500"))["value"]
            except Exception:  # noqa: BLE001
                messages.error(
                    request,
                    "Could not reach the conversion service. Start the server and try again. chnage me",
                )
                return render(request, "register/register.html", {"form": form})

            opening_balance = Decimal(str(opening)).quantize(Decimal("0.01"))

            try:
                with transaction.atomic():
                    user = form.save(commit=False)
                    user.email = form.cleaned_data["email"]
                    user.is_staff = False
                    user.is_superuser = False
                    user.save()
                    Account.objects.create(user=user, currency=currency, balance=opening_balance)
            except Exception as exc:  # noqa: BLE001
                messages.error(request, f"Registration failed unexpectedly: {exc}. chnage me")
                return render(request, "register/register.html", {"form": form})

            login(request, user)

            messages.success(request, "Welcome — your pretend-money wallet is ready. chnage me")

            return redirect(settings.LOGIN_REDIRECT_URL)

    return render(request, "register/register.html", {"form": form})
