# Bathla Social Media Bot

A bot that researches social media trends for Bathla Aluminium, so the brand page stays active and visible. Brand awareness is the main aim; conversions are a bonus.

Status: planning/notes stage. The actual bot code (built and unit-tested in a prior session, delivered as `bathla-social-bot.zip`) has not been pushed here yet — this repo currently holds only the project notes. Code will be added as it's recovered or rebuilt.

## What was decided

- **Sources (v1):** X, Google Trends, YouTube, plus an "idea scout" that looks for creative or unusual ladder, home and DIY content from any brand or creator, not only competitors.
- **Left out of v1:** Facebook. Instagram trends wait for Meta App Review (phase 2).
- **Report:** a Google Sheet, shared view-only with the Bathla domain, not "anyone with the link".
- **Email:** a weekly email to the boss, sent as a reply in the same thread (one thread per month), so it works while the owner is out of office.
- **Content plan:** drafted monthly with a 70/20/10 split (Education / Solution / Culture). A person approves it before anything is posted.
- **Posting:** done later by Instinct (the WhatsApp agent that posts images to Instagram). Not connected yet.
- **Hosting:** GitHub Actions on a schedule, with Supabase for storage. Not Render, not n8n.

## How it runs (IST)

| Job | When | What it does |
|---|---|---|
| daily | 07:00 | collect trends, Claude scores each for Bathla relevance, save to Supabase |
| weekly | Mon 09:00 | summary into the Sheet, reply in the same email thread |
| monthly | 25th, 09:00 | draft next month's plan, email the approver |

## Safeguards

- Every link comes from a collector or a real search result. Made-up links are dropped.
- The 70/20/10 mix is set in code, not by the model.
- A failing source is skipped and named in the report. Crashes email the builder, not the boss.
- Caps on X reads per day, web searches per run and items scored per run.
- Sheet text is written as plain text, and email HTML is escaped.

## Cost (monthly, approx.)

| Item | ₹ |
|---|---|
| Claude API (separate from the Claude membership) | 1,900 – 5,700 |
| X API (pay per use) | 950 – 1,900 |
| GitHub Actions, Supabase, Google, YouTube | free |
| **Total** | **2,900 – 7,600** |

## Known limits

- Google Trends uses `pytrends`, which is unofficial and may break.
- Workspace admin policy may block domain-only sharing. The bot logs a warning, and the link then has to be shared by hand.
- GitHub scheduled runs can start a few minutes late.

## Not built yet (phase 2 and 3)

- Instagram hashtag and Business Discovery collectors (after Meta approval).
- Competitor and own-account insights tabs.
- Hand-off of approved plan items to Instinct for posting.

## Setup checklist (once code lands)

1. Supabase: new project, run `supabase_schema.sql`.
2. Google Cloud: enable Gmail, Sheets and Drive APIs. Create a Desktop OAuth client with the consent screen set to **Internal**. Run `scripts/get_google_token.py` once.
3. Get keys: Anthropic API (with a spend limit), X bearer token (with credit), YouTube Data API.
4. Add GitHub secrets: `ANTHROPIC_API_KEY`, `X_BEARER_TOKEN`, `YOUTUBE_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN`, `REPORT_TO`, `ALERT_EMAIL`, `APPROVER_EMAIL`.
5. Edit `config.yaml`: set `sharing.domain` and add festival dates.
6. Run the daily and weekly workflows by hand and check the Sheet and email.
7. Start the Meta App Review for Instagram.
