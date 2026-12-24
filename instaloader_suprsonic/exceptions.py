"""Exceptions mirroring instaloader's common failure classes, plus Suprsonic key and credit errors."""

from __future__ import annotations


class InstaloaderException(Exception):
    """Base exception for instaloader-suprsonic."""


class ConnectionException(InstaloaderException):
    """Raised when the Suprsonic API or media download cannot be reached."""


class BadResponseException(InstaloaderException):
    """Raised when a post or video cannot be delivered (private, deleted, or unsupported)."""

    def __init__(self, message: str, status: int | None = None, payment_url: str | None = None):
        super().__init__(message)
        self.status = status
        self.payment_url = payment_url


class LoginRequiredException(BadResponseException):
    """Raised when content requires authentication (private account or login-only media)."""


class NoKey(InstaloaderException):
    """Raised when SUPRSONIC_API_KEY is missing."""


class InsufficientCredits(BadResponseException):
    """Raised when the Suprsonic account has too few credits (HTTP 402)."""


class NotReady(ConnectionException):
    """Raised when a long video job does not complete within the wait window."""
