"""HTTP views for payment workflows, dashboards, privileged staff screens and FX REST."""

from __future__ import annotations

import logging
from decimal import Decimal
from functools import wraps
from typing import Any

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy
from django.views.decorators.clickjacking import xframe_options_deny
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_http_methods

from payapp.currency import convert_amount

from payapp.forms import PaymentForm, PaymentRequestForm, StaffAdminCreationForm

from payapp.models import Account, Notification, Payment, PaymentRequest

from payapp.services import convert_for_business_logic


LOGGER = logging.getLogger(__name__)
User = get_user_model()


def _conversion_payload(currency1: str, currency2: str, amount: Decimal) -> dict[str, Any]:
    rate, value = convert_amount(Decimal(amount), currency1, currency2)
    rate_repr = format(rate.normalize(), "f")
    rate_repr = rate_repr.rstrip("0").rstrip(".") if "." in rate_repr else rate_repr

    return {
        "currency1": currency1.upper(),
        "currency2": currency2.upper(),
        "amount_currency1": f"{Decimal(amount).quantize(Decimal('0.01')):.2f}",
        "rate": rate_repr,
        "value": f"{value.quantize(Decimal('0.01')):.2f}",
    }


@ensure_csrf_cookie
@xframe_options_deny
@require_GET
def conversion_api(request: HttpRequest, c1: str, c2: str, amount: str) -> HttpResponse:
    """
    GET-only FX endpoint mandated by coursework:

    `/webapps2026/conversion/{currency1}/{currency2}/{amount_of_currency1}`
    """
    try:
        amount_dec = Decimal(str(amount))
        if amount_dec <= Decimal("0"):
            return JsonResponse({"detail": "Amount must be positive. chnage me"}, status=400)
        payload = _conversion_payload(c1, c2, amount_dec)
        return JsonResponse(payload)
    except (ValueError, ArithmeticError):
        LOGGER.info("conversion failure for %s/%s/%s", c1, c2, amount)
        return JsonResponse({"detail": "Unsupported currencies or malformed amount. chnage me"}, status=400)


def home_redirect(request: HttpRequest) -> HttpResponse:
    if not request.user.is_authenticated:
        return redirect(f"{settings.LOGIN_URL}?next=/webapps2026/")
    if request.user.is_staff:
        return redirect("staff_home")
    return redirect("user_home")


def require_customer(view):
    """Keep customer journeys separate from the administrator console."""

    @login_required
    @wraps(view)
    def _wrapped(request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        if request.user.is_staff:
            messages.info(request, "Administrator accounts use the staff console instead. chnage me")
            return redirect("staff_home")
        return view(request, *args, **kwargs)

    return _wrapped


@require_customer
def user_home(request: HttpRequest) -> HttpResponse:
    #
    c2 = PaymentRequest.objects.filter(payer=request.user, status=PaymentRequest.REQUESTED).count()
    recent_sent = Payment.objects.filter(sender=request.user)[:10]
    recent_received = Payment.objects.filter(recipient=request.user)[:10]
    ctx = {}
    ctx["pending_payment_requests_count"] = c2
    ctx["account"] = request.user.account
    ctx["recent_sent"] = recent_sent
    ctx["recent_received"] = recent_received
    return render(request, "payapp/user_dashboard.html", ctx)


@login_required
def notifications_list(request: HttpRequest) -> HttpResponse:
    if request.user.is_staff:
        return redirect("staff_home")
    notifications = Notification.objects.filter(recipient=request.user).select_related(
        "payment",
        "payment_request",
        "payment_request__requester",
        "payment__sender",
    )
    pending = PaymentRequest.objects.filter(
        payer=request.user,
        status=PaymentRequest.REQUESTED,
    ).select_related("requester")
    return render(
        request,
        "payapp/notifications.html",
        {"notifications": notifications, "pending_requests": pending},
    )


@require_customer
def transactions_list(request: HttpRequest) -> HttpResponse:
    # intentionally straightforward, with normal loops and list appends
    actor = request.user
    timeline = []
    all_payments = Payment.objects.select_related("sender", "recipient").all()
    for p in all_payments:
        if p.sender_id == actor.id:
            timeline.append(
                {
                    "stamp": p.created_at,
                    "headline": f"Outgoing -> {p.recipient.username}",
                    "body": f"You sent {p.amount_sent} {p.sender_currency}; beneficiary got {p.amount_received} {p.recipient_currency}",
                }
            )
        if p.recipient_id == actor.id:
            timeline.append(
                {
                    "stamp": p.created_at,
                    "headline": f"Incoming <- {p.sender.username}",
                    "body": f"Received {p.amount_received} {p.recipient_currency} (sender used {p.amount_sent} {p.sender_currency})",
                }
            )

    reqs = PaymentRequest.objects.select_related("requester", "payer").all()
    for r in reqs:
        if r.requester_id == actor.id:
            timeline.append(
                {
                    "stamp": r.created_at,
                    "headline": f"You requested {r.amount} {r.currency}",
                    "body": f"Target payer: {r.payer.username} ({r.get_status_display()})",
                }
            )
        if r.payer_id == actor.id:
            timeline.append(
                {
                    "stamp": r.created_at,
                    "headline": f"{r.requester.username} requested {r.amount} {r.currency}",
                    "body": f"Current status: {r.get_status_display()}",
                }
            )

    timeline.sort(key=lambda item: item["stamp"], reverse=True)
    return render(request, "payapp/transactions.html", {"timeline": timeline})


def _execute_direct_payment(sender: User, recipient: User, amount_sender_currency: Decimal) -> Payment:
    """Volatile funds move inside one database transaction."""

    amount_sender_currency = amount_sender_currency.quantize(Decimal("0.01"))
    if amount_sender_currency <= Decimal("0"):
        raise ValueError("Amount invalid.")

    sender_account = sender.account

    recipient_account = recipient.account

    if sender_account.balance < amount_sender_currency:
        raise ValueError("Insufficient funds.")

    quote = convert_for_business_logic(
        sender_account.currency,
        recipient_account.currency,
        amount_sender_currency,
    )
    credit = Decimal(str(quote["value"])).quantize(Decimal("0.01"))
    fx_rate = Decimal(str(quote["rate"]))

    with transaction.atomic():
        payer_row = Account.objects.select_for_update().get(pk=sender_account.pk)
        recv_row = Account.objects.select_for_update().get(pk=recipient_account.pk)

        if payer_row.balance < amount_sender_currency:
            raise ValueError("Insufficient funds.")

        payer_row.balance -= amount_sender_currency
        recv_row.balance += credit
        payer_row.save(update_fields=["balance"])
        recv_row.save(update_fields=["balance"])

        payment = Payment.objects.create(
            sender=sender,
            recipient=recipient,
            sender_currency=sender_account.currency,
            recipient_currency=recipient_account.currency,
            amount_sent=amount_sender_currency,
            amount_received=credit,
            fx_rate=fx_rate,
        )

    Notification.objects.create(
        recipient=recipient,
        kind=Notification.PAYMENT_RECEIVED,
        title="Payment received",
        body=(
            f"{sender.username} transferred {amount_sender_currency} {sender_account.currency}; "
            f"wallet credited +{credit} {recipient_account.currency}"
        ),
        payment=payment,
    )
    return payment


def _execute_request_settlement(payer: User, payment_request: PaymentRequest) -> Payment:
    """Convert the demand (in the requester's currency) into a debit in the payer's wallet."""

    if payment_request.payer_id != payer.id:
        raise PermissionError("Only the targeted payer can settle this request.")

    if payment_request.status != PaymentRequest.REQUESTED:
        raise ValueError("That request is no longer open.")

    requester = payment_request.requester

    requester_account = requester.account

    payer_account = payer.account

    if payment_request.currency != requester_account.currency:
        raise ValueError("Stored request currency diverged from requester wallet.")

    demand = payment_request.amount.quantize(Decimal("0.01"))

    debit_quote = convert_for_business_logic(
        payment_request.currency,
        payer_account.currency,
        demand,
    )
    payer_debit = Decimal(str(debit_quote["value"])).quantize(Decimal("0.01"))
    fx_rate = Decimal(str(debit_quote["rate"]))

    if payer_account.balance < payer_debit:
        raise ValueError("Insufficient funds.")

    with transaction.atomic():
        locked_request = PaymentRequest.objects.select_for_update().get(pk=payment_request.pk)
        if locked_request.status != PaymentRequest.REQUESTED:
            raise ValueError("That request is no longer open.")

        payer_row = Account.objects.select_for_update().get(pk=payer_account.pk)
        requester_row = Account.objects.select_for_update().get(pk=requester_account.pk)

        if payer_row.balance < payer_debit:
            raise ValueError("Insufficient funds.")

        payer_row.balance -= payer_debit
        requester_row.balance += demand
        payer_row.save(update_fields=["balance"])
        requester_row.save(update_fields=["balance"])

        payment = Payment.objects.create(
            sender=payer,
            recipient=requester,
            sender_currency=payer_account.currency,
            recipient_currency=requester_account.currency,
            amount_sent=payer_debit,
            amount_received=demand,
            fx_rate=fx_rate,
        )

        locked_request.status = PaymentRequest.PAID
        locked_request.linked_payment = payment
        locked_request.save(update_fields=["status", "linked_payment"])

    Notification.objects.create(
        recipient=requester,
        kind=Notification.PAYMENT_RECEIVED,
        title="Requested payment completed",
        body=(
            f"{payer.username} honoured your request: +{demand} {requester_account.currency} "
            f"(they were debited {payer_debit} {payer_account.currency})."
        ),
        payment=payment,
    )
    return payment


@require_customer
@require_http_methods(["GET", "POST"])
def make_payment_view(request: HttpRequest) -> HttpResponse:
    payer = request.user

    payer_account = payer.account

    linked: PaymentRequest | None = None

    linked_id = request.GET.get("fulfill") or None

    if linked_id:
        try:
            linked_pk = int(linked_id)
        except (TypeError, ValueError):
            linked_pk = None
        if linked_pk is not None:
            linked = (
                PaymentRequest.objects.select_related("requester", "payer")
                .filter(id=linked_pk, payer=payer, status=PaymentRequest.REQUESTED)
                .first()
            )

    initial = None

    if linked:
        initial = {"recipient_email": linked.requester.email, "amount": f"{linked.amount:.2f}"}

    if request.method == "POST":
        posted_link = request.POST.get("linked_request_id")
        if posted_link:
            try:
                posted_pk = int(posted_link)
            except (TypeError, ValueError):
                posted_pk = None
            if posted_pk is None:
                messages.error(request, "Invalid settlement reference. chnage me")
                return redirect("make_payment")
            linked = get_object_or_404(
                PaymentRequest,
                id=posted_pk,
                payer=payer,
                status=PaymentRequest.REQUESTED,
            )

        data = request.POST.copy()

        if linked:
            data["recipient_email"] = linked.requester.email

        form = PaymentForm(data, payer_currency=payer_account.currency)

        form.payer_user = payer

        if linked:
            form.fields["recipient_email"].widget.attrs["readonly"] = "readonly"
            form.fields["amount"].widget.attrs["readonly"] = "readonly"

        if form.is_valid():
            recipient = form.recipient_user

            try:
                if linked:
                    settled_amount = Decimal(str(form.cleaned_data["amount"])).quantize(Decimal("0.01"))

                    if settled_amount != linked.amount.quantize(Decimal("0.01")):
                        raise ValueError("Submitted amount does not match the open request.")

                    if (form.cleaned_data.get("recipient_email") or "").strip().lower() != (
                        linked.requester.email.strip().lower()
                    ):
                        raise ValueError("Beneficiary email does not match the request.")

                    _execute_request_settlement(payer, linked)

                else:
                    amount = Decimal(str(form.cleaned_data["amount"]))

                    _execute_direct_payment(payer, recipient, amount)

            except ValueError as exc:

                messages.error(request, f"{exc} chnage me")

            except PermissionError as exc:

                messages.error(request, f"{exc} chnage me")

            except Exception as exc:  # noqa: BLE001

                LOGGER.exception("payment failure: %s", exc)

                messages.error(request, "Currency conversion or settlement failed; try again shortly. chnage me")

            else:

                messages.success(request, "Payment completed successfully. chnage me")

                return redirect("user_home")

    else:

        form = PaymentForm(initial=initial, payer_currency=payer_account.currency)

        form.payer_user = payer

        if linked:
            form.fields["recipient_email"].widget.attrs["readonly"] = "readonly"
            form.fields["amount"].widget.attrs["readonly"] = "readonly"

    return render(
        request,
        "payapp/make_payment.html",
        {
            "form": form,
            "wallet_currency": payer_account.currency,
            "linked_request": linked,
            "linked_request_id": str(linked.id) if linked else "",
        },
    )


@require_customer
@require_http_methods(["GET", "POST"])
def payment_request_create(request: HttpRequest) -> HttpResponse:
    issuer = request.user

    issuer_account = issuer.account

    form = PaymentRequestForm()

    form.requester_user = issuer

    form.fields["amount"].help_text = f"Denominated in your wallet currency ({issuer_account.currency})."

    if request.method == "POST":

        form = PaymentRequestForm(request.POST)

        form.requester_user = issuer

        if form.is_valid():

            target = form.target_payer_user

            amount = Decimal(str(form.cleaned_data["amount"])).quantize(Decimal("0.01"))

            with transaction.atomic():

                pr = PaymentRequest.objects.create(
                    requester=issuer,
                    payer=target,
                    currency=issuer_account.currency,
                    amount=amount,
                )

                Notification.objects.create(
                    recipient=target,
                    kind=Notification.PAYMENT_REQUEST,
                    title="Payment requested",
                    body=(
                        f"{issuer.get_full_name() or issuer.username} asked for "
                        f"{amount} {issuer_account.currency} pretended-money."
                    ),
                    payment_request=pr,
                )

            messages.success(request, "Payment request sent. chnage me")

            return redirect("notifications")

    return render(request, "payapp/request_payment.html", {"form": form})


@login_required
@require_http_methods(["POST"])
def reject_payment_request(request: HttpRequest, pk: int) -> HttpResponse:
    pr = get_object_or_404(
        PaymentRequest.objects.select_related("requester"),
        pk=pk,
        payer=request.user,
        status=PaymentRequest.REQUESTED,
    )

    with transaction.atomic():
        locked = PaymentRequest.objects.select_for_update().get(pk=pr.pk)
        if locked.status != PaymentRequest.REQUESTED:
            messages.error(request, "That request is already closed. chnage me")
            return redirect("notifications")

        locked.status = PaymentRequest.REJECTED

        locked.save(update_fields=["status"])

    Notification.objects.create(
        recipient=locked.requester,
        kind=Notification.PAYMENT_REQUEST_REJECTED,
        title="Payment request declined",
        body=(
            f"{request.user.username} declined your request for {locked.amount} {locked.currency}."
        ),
        payment_request=locked,
    )

    messages.info(request, "Request rejected. chnage me")

    return redirect("notifications")


@login_required
@user_passes_test(lambda user: user.is_staff, login_url=reverse_lazy("home"))
def staff_home(request: HttpRequest) -> HttpResponse:
    stats = {
        "customers": User.objects.filter(is_staff=False).count(),
        "admins": User.objects.filter(is_staff=True).count(),
        "payments": Payment.objects.count(),
    }

    return render(request, "payapp/staff_dashboard.html", stats)


@login_required
@user_passes_test(lambda user: user.is_staff, login_url=reverse_lazy("home"))
def staff_user_accounts(request: HttpRequest) -> HttpResponse:
    accounts = Account.objects.select_related("user").order_by("user__username")
    return render(request, "payapp/staff_users.html", {"accounts": accounts})


@login_required
@user_passes_test(lambda user: user.is_staff, login_url=reverse_lazy("home"))
def staff_all_payments(request: HttpRequest) -> HttpResponse:
    payments = Payment.objects.select_related("sender", "recipient").order_by("-created_at")
    return render(request, "payapp/staff_transactions.html", {"payments": payments})


@login_required
@user_passes_test(lambda user: user.is_staff, login_url=reverse_lazy("home"))
@require_http_methods(["GET", "POST"])
def staff_register_admin(request: HttpRequest) -> HttpResponse:
    form = StaffAdminCreationForm()

    if request.method == "POST":

        form = StaffAdminCreationForm(request.POST)

        if form.is_valid():

            currency = form.cleaned_data["currency"]

            with transaction.atomic():

                user_obj = form.save()

                balance = convert_for_business_logic("GBP", currency, Decimal("500"))["value"]

                Account.objects.create(
                    user=user_obj,
                    currency=currency,
                    balance=Decimal(str(balance)).quantize(Decimal("0.01")),
                )

            messages.success(request, "New administrator registered. chnage me")

            return redirect("staff_home")

    return render(request, "payapp/staff_admin_register.html", {"form": form})
