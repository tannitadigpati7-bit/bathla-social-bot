"""Run this once on your own computer to get the Google refresh token.

1. In Google Cloud Console, create an OAuth client of type "Desktop app" and download client_secret.json.
   Enable the Gmail API, Google Sheets API and Google Drive API on the project.
   Set the OAuth consent screen to "Internal" (Workspace). A "Testing" app loses its token after 7 days.
2. Put client_secret.json next to this script and run:  python scripts/get_google_token.py
3. Sign in with the account that should SEND the weekly email and OWN the Sheet.
4. Copy the three printed values into your GitHub repository secrets.
"""
import json
import sys
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from bathla_bot.google_auth import SCOPES  # noqa: E402

secret = Path(__file__).with_name("client_secret.json")
if not secret.exists():
    sys.exit("client_secret.json not found next to this script.")
flow = InstalledAppFlow.from_client_secrets_file(str(secret), SCOPES)
creds = flow.run_local_server(port=0, access_type="offline", prompt="consent")
info = json.loads(secret.read_text())
cfg = info.get("installed") or info.get("web")
print("\nAdd these as secrets:\n")
print("GOOGLE_CLIENT_ID=" + cfg["client_id"])
print("GOOGLE_CLIENT_SECRET=" + cfg["client_secret"])
print("GOOGLE_REFRESH_TOKEN=" + creds.refresh_token)
