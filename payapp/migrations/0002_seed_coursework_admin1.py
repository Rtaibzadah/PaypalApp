"""Seed privileged operator referenced in coursework rubric."""

from decimal import Decimal

from django.contrib.auth.hashers import make_password
from django.db import migrations


def forwards(apps, schema_editor):
    User = apps.get_model("auth", "User")
    Account = apps.get_model("payapp", "Account")

    if User.objects.filter(username="admin1").exists():
        return

    admin_user = User(
        username="admin1",
        email="admin1@coursework.local",
        first_name="Coursework",
        last_name="Administrator",
        is_staff=True,
        is_superuser=True,
        is_active=True,
        password=make_password("admin1"),
    )
    admin_user.save()
    Account.objects.create(user=admin_user, currency="GBP", balance=Decimal("500.00"))


class Migration(migrations.Migration):
    dependencies = [
        ("payapp", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(forwards, migrations.RunPython.noop),
    ]
