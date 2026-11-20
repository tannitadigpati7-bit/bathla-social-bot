from __future__ import annotations

import base64
import logging
from email.message import EmailMessage

from .config import env

log = logging.getLogger("bathla_bot")


def thread_headers(state: dict | None, base_subject: str) -> dict:
    """Work out the subject and threading headers for the next email in a thread.

    First email of a thread: plain subject, no headers.
    Later emails: 'Re: <subject>', In-Reply-To the latest message, References the whole chain, plus the Gmail threadId.
    """
    if not state:
        return {"subject": base_subject, "in_reply_to": None, "references": None, "thread_id": None}
    subject = state.get("subject", base_subject)
    if not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    ids = state.get("message_ids", [])
    return {"subject": subject, "in_reply_to": ids[-1] if ids else None,
            "references": " ".join(ids) if ids else None, "thread_id": state.get("thread_id")}


def build_raw(to: str, subject: str, text: str, html: str | None,
              in_reply_to: str | None = None, references: str | None = None) -> str:
    msg = EmailMessage()
    msg["To"] = to
    msg["Subject"] = subject  # From is left out: Gmail fills it with the authorised account
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
    if references:
        msg["References"] = references
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


class Mailer:
    def __init__(self, creds, store, cfg: dict):
        from googleapiclient.discovery import build

        self.svc = build("gmail", "v1", credentials=creds, cache_discovery=False)
        self.store = store
        self.cfg = cfg

    def _message_id(self, gmail_id: str) -> str | None:
        try:
            m = self.svc.users().messages().get(userId="me", id=gmail_id, format="metadata",
                                                metadataHeaders=["Message-ID", "Message-Id"]).execute()
            for h in m.get("payload", {}).get("headers", []):
                if h["name"].lower() == "message-id":
                    return h["value"]
        except Exception as e:  # threading still works through threadId and subject
            log.warning("Could not read Message-ID of the sent email: %s", e)
        return None

    def send(self, to: str, subject: str, text: str, html: str | None = None, thread_key: str | None = None) -> dict:
        """Send an email. With thread_key, the first send starts a thread and later sends reply inside it."""
        state = self.store.get_kv("thread:" + thread_key) if thread_key else None
        h = thread_headers(state, subject)
        raw = build_raw(to, h["subject"], text, html, h["in_reply_to"], h["references"])
        body = {"raw": raw}
        if h["thread_id"]:
            body["threadId"] = h["thread_id"]
        sent = self.svc.users().messages().send(userId="me", body=body).execute()
        if thread_key:
            mid = self._message_id(sent["id"])
            ids = list((state or {}).get("message_ids", [])) + ([mid] if mid else [])
            self.store.set_kv("thread:" + thread_key, {"thread_id": sent.get("threadId"),
                                                       "subject": (state or {}).get("subject", subject),
                                                       "message_ids": ids})
        return sent

    def alert(self, subject: str, text: str) -> None:
        to = env("ALERT_EMAIL")
        if to:
            self.send(to, "[Bathla bot] " + subject, text)
