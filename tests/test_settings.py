from axt_google_api.settings import GoogleBaseSettings


def test_default_settings() -> None:
    settings = GoogleBaseSettings()

    assert settings.auth_uri == "https://accounts.google.com/o/oauth2/auth"
    assert settings.token_uri == "https://oauth2.googleapis.com/token"


def test_settings_read_environment(monkeypatch) -> None:
    monkeypatch.setenv("GOOGLE_AUTH_URI", "https://auth.example.test")
    monkeypatch.setenv("GOOGLE_TOKEN_URI", "https://token.example.test")

    settings = GoogleBaseSettings()

    assert settings.auth_uri == "https://auth.example.test"
    assert settings.token_uri == "https://token.example.test"
