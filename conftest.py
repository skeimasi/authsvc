import re

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.authentication.sms.backends.memory import MemorySMSBackend

PHONE = "+31612345678"
OTHER_PHONE = "+31687654321"


@pytest.fixture(autouse=True)
def _isolate(db):
    """Fresh cache (throttles) and SMS outbox for every test."""
    cache.clear()
    MemorySMSBackend.outbox.clear()
    MemorySMSBackend.fail = False
    yield
    cache.clear()


@pytest.fixture
def phone():
    return PHONE


@pytest.fixture
def other_phone():
    return OTHER_PHONE


@pytest.fixture
def client():
    return APIClient()


@pytest.fixture
def csrf_client():
    """Client that enforces CSRF exactly like a browser would."""
    return APIClient(enforce_csrf_checks=True)


@pytest.fixture
def last_code():
    """Returns the OTP from the most recent message in the in-memory SMS outbox."""

    def _last(to: str | None = None) -> str:
        messages = [m for m in MemorySMSBackend.outbox if to is None or m[0] == to]
        return re.search(r"\b(\d{6})\b", messages[-1][1]).group(1)

    return _last


@pytest.fixture
def user(db):
    return User.objects.create_user(PHONE)


@pytest.fixture
def staff_user(db):
    return User.objects.create_user("+31611111111", is_staff=True)


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser("+31622222222", password="a-very-long-test-password-1")


@pytest.fixture
def auth_client(client, user):
    client.force_authenticate(user)
    return client


def make_client_for(user) -> APIClient:
    c = APIClient()
    c.force_authenticate(user)
    return c
