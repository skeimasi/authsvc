import uuid

from django.db import models


class OTPChallenge(models.Model):
    """One issued one-time code. The code itself is never stored, only a keyed hash."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    phone_number = models.CharField(max_length=16)
    code_hash = models.CharField(max_length=64)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    # Set when the code was used, burned (too many attempts) or superseded by a newer one.
    consumed_at = models.DateTimeField(null=True, blank=True)
    requested_ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = "authentication_otpchallenge"
        indexes = [models.Index(fields=["phone_number", "-created_at"], name="otp_phone_created_idx")]

    def __str__(self) -> str:
        return f"OTPChallenge<{self.id}>"
