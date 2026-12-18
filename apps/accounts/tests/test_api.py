import pytest

from apps.accounts.models import User
from conftest import make_client_for

ME = "/api/v1/auth/me/"
PROFILE = "/api/v1/profile/"
USERS = "/api/v1/users/"


class TestMeAndProfile:
    def test_me_requires_auth(self, client):
        assert client.get(ME).status_code == 401

    def test_me_returns_user_with_profile_and_no_secrets(self, auth_client, user):
        body = auth_client.get(ME).json()
        assert body["phone_number"] == user.phone_number and "profile" in body
        assert "password" not in body and "is_superuser" not in body

    def test_profile_get_and_patch(self, auth_client, user):
        assert auth_client.get(PROFILE).status_code == 200
        r = auth_client.patch(
            PROFILE,
            {"first_name": "Ada", "email": "ada@example.com", "timezone": "Europe/Amsterdam", "locale": "nl-NL"},
            format="json",
        )
        assert r.status_code == 200
        user.profile.refresh_from_db()
        assert (user.profile.first_name, user.profile.timezone) == ("Ada", "Europe/Amsterdam")

    @pytest.mark.parametrize(
        "payload",
        [{"timezone": "Mars/Base"}, {"locale": "not a locale"}, {"email": "nope"}, {"first_name": "x" * 101}],
    )
    def test_profile_validation(self, auth_client, payload):
        r = auth_client.patch(PROFILE, payload, format="json")
        assert r.status_code == 400 and r.json()["error"]["code"] == "validation_error"

    def test_profile_cannot_change_identity_fields(self, auth_client, user):
        auth_client.patch(PROFILE, {"user": 999, "phone_number": "+31600000000", "is_staff": True}, format="json")
        user.refresh_from_db()
        assert user.phone_number == "+31612345678" and not user.is_staff

    def test_profile_requires_auth(self, client):
        assert client.get(PROFILE).status_code == 401


class TestUserManagementPermissions:
    def test_anonymous_gets_401(self, client):
        assert client.get(USERS).status_code == 401

    def test_regular_user_gets_403(self, auth_client):
        assert auth_client.get(USERS).status_code == 403
        assert auth_client.post(USERS, {"phone_number": "+31612345679"}, format="json").status_code == 403

    def test_staff_can_list_with_pagination(self, staff_user, user):
        for i in range(25):
            User.objects.create_user(f"+3161000{i:04d}")
        c = make_client_for(staff_user)
        r = c.get(USERS)
        assert r.status_code == 200
        body = r.json()
        assert body["count"] == 27 and len(body["results"]) == 20 and body["next"]
        assert len(c.get(USERS, {"page_size": 5}).json()["results"]) == 5

    def test_search_and_filter(self, staff_user, user):
        c = make_client_for(staff_user)
        assert c.get(USERS, {"search": "612345678"}).json()["count"] == 1
        assert c.get(USERS, {"is_staff": "true"}).json()["count"] == 1

    def test_staff_creates_user(self, staff_user):
        c = make_client_for(staff_user)
        r = c.post(USERS, {"phone_number": "+31 6 1234 5679", "profile": {"first_name": "Bob"}}, format="json")
        assert r.status_code == 201
        assert r.json()["phone_number"] == "+31612345679" and r.json()["profile"]["first_name"] == "Bob"

    def test_create_duplicate_rejected(self, staff_user, user):
        c = make_client_for(staff_user)
        r = c.post(USERS, {"phone_number": user.phone_number}, format="json")
        assert r.status_code == 400 and "phone_number" in r.json()["error"]["details"]

    def test_create_invalid_phone_rejected(self, staff_user):
        assert make_client_for(staff_user).post(USERS, {"phone_number": "12"}, format="json").status_code == 400

    def test_staff_cannot_grant_staff(self, staff_user, user):
        r = make_client_for(staff_user).patch(f"{USERS}{user.pk}/", {"is_staff": True}, format="json")
        assert r.status_code == 400
        user.refresh_from_db()
        assert not user.is_staff

    def test_superuser_can_grant_staff(self, superuser, user):
        r = make_client_for(superuser).patch(f"{USERS}{user.pk}/", {"is_staff": True}, format="json")
        assert r.status_code == 200
        user.refresh_from_db()
        assert user.is_staff

    def test_staff_cannot_touch_other_staff_or_superuser(self, staff_user, superuser):
        c = make_client_for(staff_user)
        assert c.patch(f"{USERS}{superuser.pk}/", {"is_active": False}, format="json").status_code == 403
        assert c.delete(f"{USERS}{superuser.pk}/").status_code == 403
        superuser.refresh_from_db()
        assert superuser.is_active

    def test_phone_number_immutable_via_update(self, staff_user, user):
        make_client_for(staff_user).patch(f"{USERS}{user.pk}/", {"phone_number": "+31600000000"}, format="json")
        user.refresh_from_db()
        assert user.phone_number == "+31612345678"

    def test_delete_deactivates_not_removes(self, staff_user, user):
        r = make_client_for(staff_user).delete(f"{USERS}{user.pk}/")
        assert r.status_code == 204
        user.refresh_from_db()
        assert user.is_active is False and User.objects.filter(pk=user.pk).exists()

    def test_update_profile_and_state(self, staff_user, user):
        r = make_client_for(staff_user).patch(
            f"{USERS}{user.pk}/", {"is_active": False, "profile": {"last_name": "Lovelace"}}, format="json"
        )
        assert r.status_code == 200 and r.json()["profile"]["last_name"] == "Lovelace" and r.json()["is_active"] is False

    def test_unknown_user_404_in_error_format(self, staff_user):
        r = make_client_for(staff_user).get(f"{USERS}00000000-0000-0000-0000-000000000000/")
        assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"

    def test_put_not_allowed(self, staff_user, user):
        assert make_client_for(staff_user).put(f"{USERS}{user.pk}/", {}, format="json").status_code == 405

    def test_inactive_staff_loses_access(self, staff_user):
        c = make_client_for(staff_user)
        staff_user.is_active = False
        staff_user.save()
        assert c.get(USERS).status_code in (401, 403)
