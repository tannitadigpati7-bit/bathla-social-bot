from __future__ import annotations

import logging

log = logging.getLogger("bathla_bot")

TABS = ["Summary", "Trends", "Ideas", "Competitors", "Our performance", "Content plan", "Archive"]
PLACEHOLDERS = {
    "Competitors": [["Competitor tracking starts after Meta approves the Instagram data access."]],
    "Our performance": [["Reach, saves, shares and follower growth appear here once Instagram insights are connected."]],
    "Archive": [["Week", "Headline"]],
}


def clean(rows: list[list]) -> list[list]:
    """Sheets values must be str or numbers. Everything is written RAW so scraped text can never run as a formula."""
    out = []
    for r in rows:
        out.append(["" if c is None else (c if isinstance(c, (int, float)) else str(c)) for c in r])
    return out


class Sheets:
    def __init__(self, creds, store, cfg: dict):
        from googleapiclient.discovery import build

        self.svc = build("sheets", "v4", credentials=creds, cache_discovery=False)
        self.drive = build("drive", "v3", credentials=creds, cache_discovery=False)
        self.store = store
        self.cfg = cfg

    def ensure_workbook(self) -> tuple[str, str]:
        known = self.store.get_kv("sheet")
        if known:
            return known["id"], known["url"]
        body = {"properties": {"title": "Bathla social media tracker"},
                "sheets": [{"properties": {"title": t}} for t in TABS]}
        sp = self.svc.spreadsheets().create(body=body, fields="spreadsheetId,spreadsheetUrl").execute()
        sid, url = sp["spreadsheetId"], sp["spreadsheetUrl"]
        for tab, rows in PLACEHOLDERS.items():
            self._write(sid, tab, rows)
        self._share(sid)
        self.store.set_kv("sheet", {"id": sid, "url": url})
        return sid, url

    def _share(self, sid: str) -> None:
        domain = (self.cfg.get("sharing", {}) or {}).get("domain")
        if not domain:
            log.warning("sharing.domain is empty in config.yaml: share the Sheet manually.")
            return
        try:
            self.drive.permissions().create(fileId=sid, body={"type": "domain", "role": "reader", "domain": domain},
                                            sendNotificationEmail=False).execute()
        except Exception as e:  # Workspace admins can block domain sharing
            log.warning("Could not share with %s (%s). Share the Sheet manually.", domain, e)

    def _sheet_ids(self, sid: str) -> dict[str, int]:
        meta = self.svc.spreadsheets().get(spreadsheetId=sid, fields="sheets.properties").execute()
        return {s["properties"]["title"]: s["properties"]["sheetId"] for s in meta["sheets"]}

    def _write(self, sid: str, tab: str, rows: list[list]) -> None:
        self.svc.spreadsheets().values().clear(spreadsheetId=sid, range=tab, body={}).execute()
        self.svc.spreadsheets().values().update(spreadsheetId=sid, range="%s!A1" % tab, valueInputOption="RAW",
                                                body={"values": clean(rows)}).execute()

    def write_tab(self, sid: str, tab: str, rows: list[list], header: bool = True) -> None:
        self._write(sid, tab, rows)
        tab_id = self._sheet_ids(sid).get(tab)
        if tab_id is None:
            return
        reqs = [
            {"repeatCell": {"range": {"sheetId": tab_id}, "cell": {"userEnteredFormat": {"wrapStrategy": "WRAP",
                            "verticalAlignment": "TOP"}}, "fields": "userEnteredFormat(wrapStrategy,verticalAlignment)"}},
            {"updateDimensionProperties": {"range": {"sheetId": tab_id, "dimension": "COLUMNS", "startIndex": 0,
                                                      "endIndex": 10},
                                           "properties": {"pixelSize": 220}, "fields": "pixelSize"}},
        ]
        if header:
            reqs += [
                {"repeatCell": {"range": {"sheetId": tab_id, "startRowIndex": 0, "endRowIndex": 1},
                                "cell": {"userEnteredFormat": {"textFormat": {"bold": True}}},
                                "fields": "userEnteredFormat.textFormat.bold"}},
                {"updateSheetProperties": {"properties": {"sheetId": tab_id, "gridProperties": {"frozenRowCount": 1}},
                                           "fields": "gridProperties.frozenRowCount"}},
            ]
        self.svc.spreadsheets().batchUpdate(spreadsheetId=sid, body={"requests": reqs}).execute()

    def append_rows(self, sid: str, tab: str, rows: list[list]) -> None:
        self.svc.spreadsheets().values().append(spreadsheetId=sid, range=tab, valueInputOption="RAW",
                                                insertDataOption="INSERT_ROWS", body={"values": clean(rows)}).execute()
