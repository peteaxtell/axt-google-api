import base64
import json
from collections.abc import Callable
from typing import Any

from googleapiclient.errors import HttpError
from pydantic import SecretStr
from tenacity import (
    RetryError,
    Retrying,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

from axt_google_api.base import GoogleClient
from axt_google_api.exceptions import ApiRateLimitError, MessageNotFoundError
from axt_google_api.exceptions.exceptions import HistoryNotFoundError

MAX_RETRY_ATTEMPTS = 6
MAX_RETRY_DELAY_SECONDS = 60
RETRYABLE_403_REASONS = {
    "dailyLimitExceeded",
    "rateLimitExceeded",
    "userRateLimitExceeded",
}


class GmailClient(GoogleClient):
    """Client for interacting with the Gmail API."""

    def __init__(
        self,
        client_id: str,
        client_secret: SecretStr,
        refresh_token: SecretStr,
    ) -> None:
        """Initialize the GmailClient."""
        super().__init__(
            service_name="gmail",
            client_id=client_id,
            client_secret=client_secret,
            refresh_token=refresh_token,
        )

    def _get_email_body(self, message: dict) -> str:
        """Extract the email body from the message payload.

        Args:
            message: The email message dictionary.
        Returns:
            The email body as a string.
        """

        mime = message.get("mimeType", "")
        data = message.get("body", {}).get("data")

        if mime in ["text/plain", "text/html"] and data:
            decoded = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))
            return decoded.decode("utf-8", errors="replace")

        for part in message.get("parts", []):
            result = self._get_email_body(part)
            if result:
                return result

        return ""

    @staticmethod
    def _execute_with_quota_retry(execute: Callable[[], Any]) -> Any:
        """Retry Gmail quota errors with bounded exponential backoff and jitter."""
        retrying = Retrying(
            retry=retry_if_exception(GmailClient._is_retryable_quota_error),
            wait=wait_random_exponential(min=1, max=MAX_RETRY_DELAY_SECONDS),
            stop=stop_after_attempt(MAX_RETRY_ATTEMPTS),
        )
        try:
            return retrying(execute)
        except RetryError as error:
            last_error = error.last_attempt.exception()
            raise ApiRateLimitError(
                f"Gmail API rate limit persisted after {MAX_RETRY_ATTEMPTS} attempts."
            ) from last_error

    @staticmethod
    def _is_retryable_quota_error(error: BaseException) -> bool:
        """Identify Gmail rate-limit responses that are safe to retry."""
        if not isinstance(error, HttpError):
            return False
        if error.resp.status == 429:
            return True
        if error.resp.status != 403:
            return False

        try:
            payload = json.loads(error.content)
        except (TypeError, ValueError):
            return False

        reasons = {
            detail.get("reason")
            for detail in payload.get("error", {}).get("errors", [])
            if isinstance(detail, dict)
        }
        return bool(reasons & RETRYABLE_403_REASONS)

    def fetch_email(self, message_id: str, client=None) -> dict:
        """Fetch an email by its message ID.

        Args:
            message_id: The ID of the email message to fetch.
            client: Optional Google API client instance. If not provided, a new client will be built.
        Returns:
            A dictionary containing `id`, `sender`, `subject`, and `body`.
        """

        if not client:
            client = self._build_client()

        with client as service:
            try:
                request = service.users().messages().get(userId="me", id=message_id)
                message = self._execute_with_quota_retry(request.execute)

                headers = {
                    h["name"].lower(): h["value"]
                    for h in message["payload"].get("headers", [])
                }

                return {
                    "id": message["id"],
                    "sender": headers.get("from"),
                    "subject": headers.get("subject"),
                    "body": self._get_email_body(message["payload"]),
                }
            except HttpError as e:
                if e.resp.status == 404:
                    raise MessageNotFoundError(
                        f"Message ID {message_id} not found."
                    ) from e
                raise

    def fetch_received_email_history(
        self,
        history_id: int,
        max_results: int = 100,
        senders_filter: list[str] | None = None,
        exclude_message_ids: list[str] | None = None,
    ) -> list[dict]:
        """Fetch history of received emails from Gmail API.

        Args:
            history_id: The history ID to fetch email history from.
            max_results: The maximum number of results to return.
            senders_filter: Optional list of sender email addresses to filter the results.
            exclude_message_ids: Optional list of message IDs to exclude from the results.
        Returns:
            A list of dictionaries containing the email information.
        """

        added_ids = set()
        deleted_ids = set()
        trash_ids = set()

        history_records: list[dict] = []

        added_messages = []

        with self._build_client() as service:
            request = (
                service.users()
                .history()
                .list(
                    userId="me",
                    startHistoryId=history_id,
                    maxResults=max_results,
                )
            )
            while request is not None:
                try:
                    response = self._execute_with_quota_retry(request.execute)
                except HttpError as e:
                    if e.resp.status == 404:
                        raise HistoryNotFoundError(
                            f"History ID {history_id} not found. It may be too old or invalid."
                        ) from e
                    raise

                history_records.extend(response.get("history", []))

                request = service.users().history().list_next(request, response)

        for history in history_records:
            if added := history.get("messagesAdded", []):
                for message in added:
                    if (
                        not exclude_message_ids
                        or message["message"]["id"] not in exclude_message_ids
                    ):
                        added_ids.add(message["message"]["id"])

            if deleted := history.get("messagesDeleted", []):
                for message in deleted:
                    deleted_ids.add(message["message"]["id"])

            if labels_added := history.get("labelsAdded", []):
                for message in labels_added:
                    if "TRASH" in message["labelIds"]:
                        trash_ids.add(message["message"]["id"])

        retained_ids = added_ids - deleted_ids - trash_ids

        for message_id in retained_ids:
            try:
                message = self.fetch_email(message_id)
            except MessageNotFoundError:
                continue

            if senders_filter is None or message["sender"] in senders_filter:
                added_messages.append(message)

        return added_messages
