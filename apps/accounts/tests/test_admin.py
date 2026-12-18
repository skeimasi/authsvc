import pytest
from django.core.management import call_command
from django.test import Client

from apps.accounts.models import User


@pytest.fixture
def admin_client(superuser):
    c = Client()
    assert c.login(phone_number=superuser.phone_number, password="a-very-long-test-password-1")
    return c


def test_superuser_can_log_in_with_phone_and_password(superuser):
    c = Client()
    r = c.post("/admin/login/", {"username": superuser.phone_number, "password": "a-very-long-test-password-1"})
    assert r.status_code == 302 and r.url == "/admin/"


def test_otp_only_user_cannot_use_password_login(user):
    assert not Client().login(phone_number=user.phone_number, password="anything")


def test_staff_without_superuser_flag_cannot_reach_admin_models(staff_user):
    c = Client()
    c.force_login(staff_user)
    assert c.get("/admin/accounts/user/").status_code == 403


def test_admin_pages_render(admin_client, user):
    assert admin_client.get("/admin/accounts/user/").status_code == 200
    assert admin_client.get(f"/admin/accounts/user/{user.pk}/change/").status_code == 200
    assert admin_client.get("/admin/accounts/user/add/").status_code == 200
    assert admin_client.get("/admin/otp_auth/otpchallenge/").status_code == 200


def test_admin_add_user_normalises_phone(admin_client):
    r = admin_client.post(
        "/admin/accounts/user/add/",
        {"phone_number": "+31 6 1234 5679", "usable_password": "false"},
    )
    assert r.status_code == 302, getattr(r, "context", None) and r.context["adminform"].form.errors
    assert User.objects.filter(phone_number="+31612345679").exists()
    assert User.objects.get(phone_number="+31612345679").profile


def test_createsuperuser_command_noninteractive(db, monkeypatch):
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "another-long-test-password-9")
    call_command("createsuperuser", "--noinput", "--phone_number", "+31612345679")
    u = User.objects.get(phone_number="+31612345679")
    assert u.is_superuser and u.is_staff and u.check_password("another-long-test-password-9")
