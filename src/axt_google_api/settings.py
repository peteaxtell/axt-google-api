from pydantic_settings import BaseSettings, SettingsConfigDict


class GoogleBaseSettings(BaseSettings):
    """Google API settings"""

    model_config = SettingsConfigDict(env_prefix="GOOGLE_")
    auth_uri: str = "https://accounts.google.com/o/oauth2/auth"
    token_uri: str = "https://oauth2.googleapis.com/token"  # noqa: S105
