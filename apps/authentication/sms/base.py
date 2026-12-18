from abc import ABC, abstractmethod


class SMSDeliveryError(Exception):
    """Raised by a backend when a message could not be handed to the gateway."""


class SMSBackend(ABC):
    """Interface every SMS gateway adapter implements.

    Authentication code only knows this interface; switching providers means writing a
    new subclass and changing the SMS_BACKEND setting.
    """

    @abstractmethod
    def send(self, phone_number: str, message: str) -> None:
        """Deliver `message` to `phone_number` (E.164) or raise SMSDeliveryError."""
