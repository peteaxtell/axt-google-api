class MessageNotFoundError(Exception):
    """Raised when a Gmail message cannot be found."""


class HistoryNotFoundError(Exception):
    """Raised when a Gmail history cannot be found."""


class ApiRateLimitError(Exception):
    """Raised when Gmail API rate limits persist after retries are exhausted."""
