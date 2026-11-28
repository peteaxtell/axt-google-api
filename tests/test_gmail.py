import base64
from unittest.mock import Mock

import httplib2
import pytest
from googleapiclient.errors import HttpError
from pydantic import SecretStr

from axt_google_api.gmail import GmailClient, GmailNotFoundError


def make_client() -> GmailClient:
    return GmailClient(
        client_id="client-id",
        client_secret=SecretStr("client-secret"),
        refresh_token=SecretStr("refresh-token"),
    )


def encode(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


def test_get_email_body_decodes_text() -> None:
    client = make_client()

    body = client._get_email_body(
        {"mimeType": "text/plain", "body": {"data": encode("Hello, world!")}}
    )

    assert body == "Hello, world!"


def test_get_email_body_uses_first_supported_nested_part() -> None:
    client = make_client()
    payload = {
        "mimeType": "multipart/alternative",
        "parts": [
            {"mimeType": "application/octet-stream", "body": {"data": encode("skip")}},
            {
                "mimeType": "text/html",
                "body": {"data": encode("<p>Hello</p>")},
            },
            {"mimeType": "text/plain", "body": {"data": encode("later part")}},
        ],
    }

    assert client._get_email_body(payload) == "<p>Hello</p>"


def test_get_email_body_replaces_invalid_utf8() -> None:
    client = make_client()
    invalid_utf8 = base64.urlsafe_b64encode(b"\xff").decode().rstrip("=")

    assert (
        client._get_email_body(
            {"mimeType": "text/plain", "body": {"data": invalid_utf8}}
        )
        == "\ufffd"
    )


def test_fetch_email_extracts_headers_and_body() -> None:
    client = make_client()
    service = Mock()
    service.users.return_value.messages.return_value.get.return_value.execute.return_value = {
        "id": "message-1",
        "payload": {
            "headers": [
                {"name": "From", "value": "sender@example.test"},
                {"name": "Subject", "value": "A subject"},
            ],
            "mimeType": "text/plain",
            "body": {"data": encode("Email body")},
        },
    }
    service.__enter__ = Mock(return_value=service)
    service.__exit__ = Mock(return_value=False)

    message = client.fetch_email("message-1", client=service)

    assert message == {
        "id": "message-1",
        "sender": "sender@example.test",
        "subject": "A subject",
        "body": "Email body",
    }
    service.users.return_value.messages.return_value.get.assert_called_once_with(
        userId="me",
        id="message-1",
    )


def test_fetch_email_converts_not_found_to_custom_exception() -> None:
    client = make_client()
    service = Mock()
    service.users.return_value.messages.return_value.get.return_value.execute.side_effect = HttpError(
        httplib2.Response({"status": "404"}), b"not found"
    )
    service.__enter__ = Mock(return_value=service)
    service.__exit__ = Mock(return_value=False)

    with pytest.raises(GmailNotFoundError, match="Message ID missing not found"):
        client.fetch_email("missing", client=service)


def test_fetch_email_retries_rate_limit_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = make_client()
    service = Mock()
    execute = service.users.return_value.messages.return_value.get.return_value.execute
    execute.side_effect = [
        HttpError(httplib2.Response({"status": "429"}), b"rate limit"),
        {
            "id": "message-1",
            "payload": {"headers": [], "mimeType": "text/plain", "body": {}},
        },
    ]
    service.__enter__ = Mock(return_value=service)
    service.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(client._execute_with_backoff.retry, "sleep", lambda _: None)

    message = client.fetch_email("message-1", client=service)

    assert message["id"] == "message-1"
    assert execute.call_count == 2


def test_fetch_received_email_history_converts_not_found_to_custom_exception(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = make_client()
    service = Mock()
    service.users.return_value.history.return_value.list.return_value.execute.side_effect = HttpError(
        httplib2.Response({"status": "404"}), b"not found"
    )
    service.__enter__ = Mock(return_value=service)
    service.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(client, "_build_client", lambda: service)

    with pytest.raises(
        GmailNotFoundError,
        match="History ID 123 not found",
    ):
        client.fetch_received_email_history(history_id=123)


def test_fetch_received_email_history_retries_rate_limit_response(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = make_client()
    service = Mock()
    request = service.users.return_value.history.return_value.list.return_value
    request.execute.side_effect = [
        HttpError(httplib2.Response({"status": "429"}), b"rate limit"),
        {"history": []},
    ]
    service.users.return_value.history.return_value.list_next.return_value = None
    service.__enter__ = Mock(return_value=service)
    service.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(client, "_build_client", lambda: service)
    monkeypatch.setattr(client._execute_with_backoff.retry, "sleep", lambda _: None)

    emails = client.fetch_received_email_history(history_id=123)

    assert emails == []
    assert request.execute.call_count == 2


def test_fetch_received_email_history_paginates_and_filters(monkeypatch) -> None:
    client = make_client()
    service = Mock()
    first_request = Mock()
    second_request = Mock()
    first_request.execute.return_value = {
        "history": [
            {"messagesAdded": [{"message": {"id": "include"}}]},
            {"messagesAdded": [{"message": {"id": "exclude"}}]},
            {"messagesAdded": [{"message": {"id": "deleted"}}]},
            {"messagesAdded": [{"message": {"id": "trashed"}}]},
        ]
    }
    second_request.execute.return_value = {
        "history": [
            {"messagesAdded": [{"message": {"id": "other-sender"}}]},
            {"messagesDeleted": [{"message": {"id": "deleted"}}]},
            {"labelsAdded": [{"message": {"id": "trashed"}, "labelIds": ["TRASH"]}]},
        ]
    }
    history = service.users.return_value.history.return_value
    history.list.return_value = first_request
    history.list_next.side_effect = [second_request, None]
    service.__enter__ = Mock(return_value=service)
    service.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(client, "_build_client", lambda: service)

    def fetch_email(message_id: str) -> dict[str, str]:
        sender = {
            "include": "alerts@example.test",
            "exclude": "alerts@example.test",
            "other-sender": "other@example.test",
            "deleted": "alerts@example.test",
            "trashed": "alerts@example.test",
        }[message_id]
        return {"id": message_id, "sender": sender}

    fetch_email_mock = Mock(side_effect=fetch_email)
    monkeypatch.setattr(client, "fetch_email", fetch_email_mock)

    emails = client.fetch_received_email_history(
        history_id=123,
        max_results=25,
        senders_filter=["alerts@example.test"],
        exclude_message_ids=["exclude"],
    )

    assert emails == [{"id": "include", "sender": "alerts@example.test"}]
    assert {call.args[0] for call in fetch_email_mock.call_args_list} == {
        "include",
        "other-sender",
    }
    history.list.assert_called_once_with(
        userId="me",
        startHistoryId=123,
        maxResults=25,
    )
    assert history.list_next.call_count == 2
    assert first_request.execute.called
    assert second_request.execute.called
