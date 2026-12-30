"""Verify both OAuth grants using read-only requests. No video changes."""

import logging
from datetime import date, timedelta

from tools.youtube_login import READ_SCOPES, READ_TOKEN, SCOPES, TOKEN


def check():
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError

    channels = set()
    ok = True
    for label, path, scopes in (("YouTube", TOKEN, SCOPES), ("Analytics", READ_TOKEN, READ_SCOPES)):
        if not path.is_file():
            print(label, "missing token")
            ok = False
            continue
        try:
            credentials = Credentials.from_authorized_user_file(str(path), scopes)
            api = build("youtube", "v3", credentials=credentials, static_discovery=True)
            items = api.channels().list(part="id", mine=True).execute().get("items", [])
            if len(items) != 1:
                print(label, "expected one channel, got", len(items))
                ok = False
                continue
            channels.add(items[0]["id"])
            if path == READ_TOKEN:
                reports = build("youtubeAnalytics", "v2", credentials=credentials, static_discovery=True)
                reports.reports().query(
                    ids="channel==MINE",
                    metrics="views",
                    startDate=str(date.today() - timedelta(days=10)),
                    endDate=str(date.today() - timedelta(days=3)),
                ).execute()
            print(label, "OK")
        except HttpError as exc:
            print(label, "HTTP", exc.resp.status)
            ok = False
        except Exception as exc:
            print(label, type(exc).__name__)
            ok = False
    if len(channels) > 1:
        print("Channel mismatch. Reauthorize the intended channel.")
        return False
    return ok


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    raise SystemExit(0 if check() else 1)
