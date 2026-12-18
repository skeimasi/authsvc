from rest_framework.authentication import SessionAuthentication


class CSRFEnforcedSessionAuthentication(SessionAuthentication):
    """Session authentication that enforces CSRF on *every* unsafe request.

    DRF's stock SessionAuthentication only checks CSRF for already-authenticated
    users, which would leave the (anonymous) OTP endpoints open to login-CSRF and
    cross-site SMS triggering. Here anonymous requests are checked too.
    """

    def authenticate(self, request):
        user = getattr(request._request, "user", None)
        self.enforce_csrf(request)
        if not user or not user.is_active:
            return None
        return (user, None)

    def authenticate_header(self, request):
        # Makes DRF answer 401 (instead of 403) for unauthenticated requests.
        return "Session"
