import base64
from typing import Any

from googleapiclient.errors import HttpError
from googleapiclient.http import HttpRequest
from pydantic import SecretStr
from tenacity import (
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_random_exponential,
)

from axt_google_api.base import GoogleClient


def _is_rate_limit_error(error: BaseException) -> bool:
    return isinstance(error, HttpError) and error.resp.status == 429


class GmailNotFoundError(ValueError):
    """Raised when a Gmail message or history record cannot be found."""


class GmailClient(GoogleClient):
    """Client for interacting with the Gmail API."""

    @staticmethod
    @retry(
        retry=retry_if_exception(_is_rate_limit_error),
        wait=wait_random_exponential(multiplier=1, min=1, max=60),
        stop=stop_after_attempt(5),
        reraise=True,
    )
    def _execute_with_backoff(request: HttpRequest) -> Any:
        return request.execute()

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
                message = self._execute_with_backoff(
                    service.users().messages().get(userId="me", id=message_id)
                )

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
                    raise GmailNotFoundError(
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
                    response = self._execute_with_backoff(request)
                except HttpError as e:
                    if e.resp.status == 404:
                        raise GmailNotFoundError(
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
            except GmailNotFoundError:
                continue

            if senders_filter is None or message["sender"] in senders_filter:
                added_messages.append(message)

        return added_messages
