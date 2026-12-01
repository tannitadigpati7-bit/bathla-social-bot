# Bathla social media bot (v1)

Collects social and search trends every day, rates them for Bathla, emails a weekly report in one thread
with a shared Google Sheet, and drafts a monthly content plan for approval. Nothing posts by itself.

```
daily   collect (X, Meta, Google Trends, YouTube) -> Gemini rates each item -> Supabase
weekly  summary -> Google Sheet (Summary, Trends, Content plan, Archive) -> reply in the same email thread
monthly plan for next month (70/20/10 pillars) -> "Content plan" tab -> email to the approver
```

Instagram and X data are phase 2, pending a Meta app review / paid X API key.
The live dashboard (GitHub Pages) shows each source's connection status.

## Set up (about 30 minutes)

1. **GitHub.** Create a private repository and push this folder. Keep it private.
2. **Supabase.** New project, open the SQL editor, run `supabase_schema.sql`.
   Copy the project URL and the `service_role` key.
3. **Google.** In Google Cloud Console enable the Gmail, Sheets and Drive APIs. Create an OAuth client of type
   *Desktop app*, set the consent screen to **Internal**, download `client_secret.json` into `scripts/`, then run
   `pip install -r requirements.txt` and `python scripts/get_google_token.py`. Sign in with the account that
   sends the email and owns the Sheet. It prints three values.
4. **Keys.** Anthropic API key (own key, with a monthly spend limit in the Console), X bearer token (with a small
   prepaid balance), YouTube Data API key.
5. **GitHub secrets** (Settings > Secrets and variables > Actions): `ANTHROPIC_API_KEY`, `X_BEARER_TOKEN`,
   `YOUTUBE_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`,
   `GOOGLE_REFRESH_TOKEN`, `REPORT_TO` (manager's email), `ALERT_EMAIL` (yours), `APPROVER_EMAIL` (who approves plans).
6. **config.yaml.** Set `sharing.domain` to the Bathla Google Workspace domain, add your hashtags and keywords,
   and add this year's lunar festivals under `planning.occasions`.
7. **Test.** Actions tab > run *Daily collect*, then *Weekly report*, by hand. Check the Sheet and the email.

Schedules (IST): daily 07:00, weekly Monday 09:00, monthly plan on the 25th at 09:00.

## Run locally

```
cp .env.example .env        # fill in the keys
python -m bathla_bot daily --dry-run      # prints results, writes nothing
python -m bathla_bot weekly --dry-run     # prints the email text
python -m bathla_bot monthly --dry-run --month 2026-12
pytest                                    # 30 tests, no keys needed
```

## What protects you from bad output

- Every URL comes from a collector or from a real web search result. The model never supplies links for trends,
  and idea-scout items whose URL was not in the actual search results are dropped.
- Pillar mix is assigned in code, not by the model, so the 70/20/10 split always holds.
- Scraped text is written to the Sheet as plain text and HTML-escaped in the email.
- Hard caps: X reads per day, web searches per run, items scored per run (all in `config.yaml`).
- A source that fails is skipped and named in the report. A failed run emails `ALERT_EMAIL`, not management.
- Items are scored once. Re-seen items are not paid for again.

## Known limits and things to check on the first live run

- Written and unit-tested here, but **not run against the live APIs** (no keys in the build environment).
  Expect to fix small things on the first real run, most likely the X response fields and the Gmail scopes.
- Google Trends uses `pytrends`, an unofficial library. If it breaks, the report says so and carries on.
- The Sheet is created on the first weekly run. If domain sharing is blocked by Workspace admin policy,
  the bot logs a warning and you share the link manually.
- GitHub scheduled runs can start a few minutes late. Do not use a public repository, GitHub pauses scheduled
  workflows on inactive public repos.
- Web search tool version is `web_search_20250305`. Set the `WEB_SEARCH_TOOL` variable to change it.
- Phase 2 (Instagram hashtags, competitors, own insights) and phase 3 (hand-off to Instinct) are not built yet.
