from ..base import SMSBackend, SMSDeliveryError


class MemorySMSBackend(SMSBackend):
    """Test backend: collects messages in `outbox`. Set `fail=True` to simulate a gateway outage."""

    outbox: list[tuple[str, str]] = []
    fail: bool = False

    def send(self, phone_number: str, message: str) -> None:
        if type(self).fail:
            raise SMSDeliveryError("simulated gateway failure")
        type(self).outbox.append((phone_number, message))
