"""User-facing registration utilising crispy-forms + Bootstrap."""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

from crispy_forms.helper import FormHelper
from crispy_forms.layout import Div, Field, Layout, Row, Submit


User = get_user_model()


class StyledAuthenticationForm(AuthenticationForm):
    def __init__(self, request=None, *args, **kwargs):
        super().__init__(request, *args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_tag = False
        self.helper.layout = Layout(
            Field("username", autofocus=True),
            Field("password"),
        )


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    currency = forms.ChoiceField(
        choices=[
            ("GBP", "GB Pounds (£)"),
            ("USD", "US dollars ($)"),
            ("EUR", "Euros (€)"),
        ],
        initial="GBP",
        label="Account currency",
        help_text="Your opening balance (£500 pretend baseline) converts into this denomination.",
    )

    class Meta(UserCreationForm.Meta):
        fields = (
            UserCreationForm.Meta.fields
            + (
                "first_name",
                "last_name",
                "email",
                "currency",
            )
        )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.fields["first_name"].required = True
        self.fields["last_name"].required = True

        self.helper = FormHelper()
        self.helper.form_tag = False
        self.helper.layout = Layout(
            Row(
                Div(Field("first_name"), css_class="col-md-6"),
                Div(Field("last_name"), css_class="col-md-6"),
            ),
            Field("username"),
            Field("email"),
            Field("currency"),
            Field("password1"),
            Field("password2"),
        )

    def clean_email(self):
        candidate = (self.cleaned_data.get("email") or "").strip().lower()
        if User.objects.filter(email__iexact=candidate).exists():
            raise forms.ValidationError("An account already uses that email address. chnage me")
        return candidate
