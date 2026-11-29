from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from pydantic import SecretStr

from axt_google_api.base import GoogleClient


def make_client() -> GoogleClient:
    return GoogleClient(
        service_name="drive",
        client_id="client-id",
        client_secret=SecretStr("client-secret"),
        refresh_token=SecretStr("refresh-token"),
    )


def test_acquire_refresh_token(monkeypatch) -> None:
    flow = Mock()
    flow.run_local_server.return_value = SimpleNamespace(refresh_token="new-refresh")
    from_client_config = Mock(return_value=flow)
    monkeypatch.setattr(
        "axt_google_api.base.InstalledAppFlow.from_client_config",
        from_client_config,
    )

    token = GoogleClient._acquire_refresh_token(
        "client-id",
        SecretStr("client-secret"),
        ["https://www.googleapis.com/auth/drive"],
    )

    assert token.get_secret_value() == "new-refresh"
    config = from_client_config.call_args.kwargs["client_config"]["installed"]
    assert config["client_id"] == "client-id"
    assert config["client_secret"] == "client-secret"
    assert config["redirect_uris"] == ["http://localhost"]
    assert flow.run_local_server.call_args.kwargs["access_type"] == "offline"
    assert flow.run_local_server.call_args.kwargs["prompt"] == "consent"


def test_acquire_refresh_token_requires_refresh_token(monkeypatch) -> None:
    flow = Mock()
    flow.run_local_server.return_value = SimpleNamespace(refresh_token=None)
    monkeypatch.setattr(
        "axt_google_api.base.InstalledAppFlow.from_client_config",
        Mock(return_value=flow),
    )

    with pytest.raises(ValueError, match="No refresh token was obtained"):
        GoogleClient._acquire_refresh_token(
            "client-id",
            SecretStr("client-secret"),
            ["scope"],
        )


def test_build_client_uses_refresh_credentials(monkeypatch) -> None:
    build = Mock(return_value=object())
    monkeypatch.setattr("axt_google_api.base.build", build)
    client = make_client()

    result = client._build_client()

    assert result is build.return_value
    assert build.call_args.args == ("drive", "v1")
    credentials = build.call_args.kwargs["credentials"]
    assert credentials.refresh_token == "refresh-token"
    assert credentials.client_id == "client-id"
    assert credentials.client_secret == "client-secret"
    assert credentials.token_uri == client._settings.token_uri
