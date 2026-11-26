from __future__ import annotations

from .config import env

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.metadata",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/drive.readonly",  # read existing product photos for image generation
]


def credentials():
    """OAuth user credentials built from a stored refresh token (see scripts/get_google_token.py)."""
    from google.oauth2.credentials import Credentials

    return Credentials(
        None,
        refresh_token=env("GOOGLE_REFRESH_TOKEN", required=True),
        token_uri="https://oauth2.googleapis.com/token",
        client_id=env("GOOGLE_CLIENT_ID", required=True),
        client_secret=env("GOOGLE_CLIENT_SECRET", required=True),
        scopes=SCOPES,
    )
