"""Crispy-compatible forms for payer flows and administrator maintenance."""

from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError

from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Row, Div, Field


User = get_user_model()


class PaymentForm(forms.Form):
    """Direct payment denominated in the signed-in payer's wallet currency."""

    recipient_email = forms.EmailField(label="Recipient email")
    amount = forms.DecimalField(
        min_value=Decimal("0.01"),
        decimal_places=2,
        max_digits=14,
        label="Amount to send",
    )

    def __init__(self, *args, **kwargs):

        kwargs.pop("payer_currency", None)
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_tag = False
        self.helper.layout = Layout(
            Field("recipient_email"),
            Row(
                Div(Field("amount", css_class="form-control"), css_class="col-md-6"),
            ),
        )
        self.recipient_user = None

    payer_user = None

    def clean_recipient_email(self):
        email = (self.cleaned_data.get("recipient_email") or "").strip().lower()
        if not email:
            raise ValidationError("Email is required. chnage me")
        try:

            recipient = User.objects.get(email__iexact=email)
        except User.DoesNotExist as exc:
            raise ValidationError("No registered user has that email address. chnage me") from exc
        if self.payer_user is not None and recipient.id == self.payer_user.id:
            raise ValidationError("You cannot send money to yourself. chnage me")
        self.recipient_user = recipient
        return email


class PaymentRequestForm(forms.Form):
    """Request that another registered user pays you."""

    payer_email = forms.EmailField(label="Payer email")
    amount = forms.DecimalField(
        min_value=Decimal("0.01"),
        decimal_places=2,
        max_digits=14,
        label="Requested amount",
    )

    def __init__(self, *args, **kwargs):

        kwargs.pop("requester_currency_display", None)
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_tag = False
        self.helper.layout = Layout(
            Field("payer_email"),
            Row(
                Div(Field("amount", css_class="form-control"), css_class="col-md-6"),
            ),
        )

    requester_user = None

    def clean_payer_email(self):
        email = (self.cleaned_data.get("payer_email") or "").strip().lower()
        try:
            payer = User.objects.get(email__iexact=email)
        except User.DoesNotExist as exc:
            raise ValidationError("No registered user has that email address. chnage me") from exc
        if self.requester_user is not None and payer.id == self.requester_user.id:
            raise ValidationError("You cannot request money from yourself. chnage me")
        self.target_payer_user = payer
        return email


class FulfillPaymentRequestForm(forms.Form):
    """Optional confirmation when settling a pending request."""

    request_id = forms.IntegerField(widget=forms.HiddenInput())


class StaffAdminCreationForm(forms.ModelForm):
    """Create another staff member with a fresh £500-equivalent starter balance."""

    password1 = forms.CharField(widget=forms.PasswordInput, label="Password")
    password2 = forms.CharField(widget=forms.PasswordInput, label="Confirm password")
    currency = forms.ChoiceField(
        choices=[
            ("GBP", "GB Pounds (£)"),
            ("USD", "US dollars ($)"),
            ("EUR", "Euros (€)"),
        ],
        initial="GBP",
        label="Account currency",
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "last_name", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_tag = False
        self.helper.layout = Layout(
            Field("username"),
            Row(
                Div(Field("first_name"), css_class="col-md-6"),
                Div(Field("last_name"), css_class="col-md-6"),
            ),
            Field("email"),
            Field("currency"),
            Field("password1"),
            Field("password2"),
        )

    def clean_email(self):
        email = (self.cleaned_data.get("email") or "").strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise ValidationError("That email is already registered. chnage me")
        return email

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get("password1")
        p2 = cleaned.get("password2")
        if p1 and p2 and p1 != p2:
            self.add_error("password2", "Passwords do not match. chnage me")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.is_staff = True
        user.is_superuser = True
        user.set_password(self.cleaned_data["password1"])
        if commit:
            user.save()
        return user
