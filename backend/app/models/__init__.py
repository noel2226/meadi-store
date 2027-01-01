"""Register all persistent models with SQLModel.metadata."""

from app.models.book import Book
from app.models.identity import AccessSession, Account, PasswordReset, ResetRateLimit

__all__ = ["AccessSession", "Account", "Book", "PasswordReset", "ResetRateLimit"]
