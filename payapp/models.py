"""Data models for balances, ledger entries and in-app notifications."""

from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Account(models.Model):
    """Exactly one pretend-money account per user."""

    GBP = "GBP"
    USD = "USD"
    EUR = "EUR"
    CURRENCY_CHOICES = [
        (GBP, "GB Pounds (£)"),
        (USD, "US dollars ($)"),
        (EUR, "Euros (€)"),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="account",
    )
    currency = models.CharField(max_length=3, choices=CURRENCY_CHOICES)
    balance = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
        default=Decimal("0.00"),
    )

    class Meta:
        ordering = ["user__username"]

    def __str__(self) -> str:
        return f"{self.user.username} ({self.currency} {self.balance})"


class Payment(models.Model):
    """Immediate pretend-money transfers between accounts."""

    sender = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sent_payments",
    )
    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_payments",
    )
    sender_currency = models.CharField(max_length=3)
    recipient_currency = models.CharField(max_length=3)
    amount_sent = models.DecimalField(max_digits=14, decimal_places=2)
    amount_received = models.DecimalField(max_digits=14, decimal_places=2)
    fx_rate = models.DecimalField(
        max_digits=18,
        decimal_places=8,
        help_text="Multiplicative rate from sender currency units to recipient currency units.",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"PAY {self.sender}→{self.recipient}: {self.amount_sent} ({self.created_at:%Y-%m-%d})"


class PaymentRequest(models.Model):
    """Asynchronous payment asks that the payer can fulfil or reject."""

    REQUESTED = "REQUESTED"
    PAID = "PAID"
    REJECTED = "REJECTED"
    STATUS_CHOICES = [
        (REQUESTED, "Requested"),
        (PAID, "Paid"),
        (REJECTED, "Rejected"),
    ]

    requester = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="issued_payment_requests",
    )
    payer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="received_payment_requests",
    )
    currency = models.CharField(max_length=3)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=REQUESTED)
    created_at = models.DateTimeField(auto_now_add=True)

    linked_payment = models.ForeignKey(
        "Payment",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="payment_request_origins",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"REQ {self.requester}→{self.payer}: {self.amount} {self.currency}"


class Notification(models.Model):
    """Mailbox-style notifications surfaced in the HTML UI."""

    PAYMENT_RECEIVED = "payment_received"
    PAYMENT_REQUEST = "payment_request"
    PAYMENT_REQUEST_REJECTED = "payment_request_rejected"
    KIND_CHOICES = [
        (PAYMENT_RECEIVED, "Payment received"),
        (PAYMENT_REQUEST, "Payment requested"),
        (PAYMENT_REQUEST_REJECTED, "Payment request rejected"),
    ]

    recipient = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    kind = models.CharField(max_length=32, choices=KIND_CHOICES)
    title = models.CharField(max_length=120)
    body = models.TextField(blank=True)
    read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    payment = models.ForeignKey(
        "Payment",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="notifications",
    )
    payment_request = models.ForeignKey(
        "PaymentRequest",
        null=True,
        blank=True,
        on_delete=models.CASCADE,
        related_name="notifications",
    )

    class Meta:
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.recipient.username}: {self.title}"
