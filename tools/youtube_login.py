"""Local desktop authorization. Never send credentials through Discord."""
import logging
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from dotenv import dotenv_values
from core.config import ENV_FILE, ROOT

HOME = Path.home() / ".avengent"
_env = dotenv_values(ENV_FILE)


def configured_path(name, fallback):
    value = (os.getenv(name) or _env.get(name) or "").strip()
    return (ROOT / Path(value).expanduser()).resolve() if value else HOME / fallback


SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]
CLIENT = configured_path("YOUTUBE_CLIENT_SECRET", "client_secret.json")
TOKEN = configured_path("YOUTUBE_TOKEN_PATH", "youtube-token.json")
READ_SCOPES = ["https://www.googleapis.com/auth/yt-analytics.readonly",
               "https://www.googleapis.com/auth/youtube.readonly"]
READ_TOKEN = configured_path("YOUTUBE_ANALYTICS_TOKEN_PATH", "analytics-token.json")


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--analytics", action="store_true")
    analytics = parser.parse_args().analytics
    from google_auth_oauthlib.flow import InstalledAppFlow
    logging.disable(logging.CRITICAL)
    client = CLIENT
    if len({CLIENT, TOKEN, READ_TOKEN}) != 3:
        raise SystemExit("OAuth client and both tokens need distinct paths.")
    if not client.is_file():
        raise SystemExit(f"Missing desktop OAuth client: {client}")
    token, scopes = (READ_TOKEN, READ_SCOPES) if analytics else (TOKEN, SCOPES)
    token.parent.mkdir(parents=True, exist_ok=True)
    flow = InstalledAppFlow.from_client_secrets_file(str(client), scopes)
    credentials = flow.run_local_server(host="127.0.0.1", port=0, prompt="consent",
                                        authorization_prompt_message="Open Google sign-in in your browser.")
    if not credentials.refresh_token:
        raise SystemExit("No refresh token received.")
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=token.parent, delete=False) as output:
        output.write(credentials.to_json())
    Path(output.name).replace(token)
    print("YouTube OAuth configured.")


if __name__ == "__main__":
    main()
