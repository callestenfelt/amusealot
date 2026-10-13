# Legacy RSS content pipeline — retired 2026-10-13

A record of the pre-newsletter RSS article pipeline. It existed **only on the
VPS**, never in this repo, until it was retired. These copies have their
credentials replaced with `REDACTED`. The originals sit root-only in
`/opt/musemaniac/legacy-rss-pipeline/` on the server, together with the
pre-retirement crontab and an undo procedure.

**It is not part of the newsletter.** The weekly newsletter
(`run_newsletter.sh`) collects news with `collect_news.py` into tables
752/753, and none of its scripts reads anything this pipeline wrote.

## What it was

| Piece | What it did | Trigger |
|---|---|---|
| `ingest_rss_content.py` | read 234 feed URLs from table 745, wrote articles to table **746** | cron 06:00 daily (`run_ingestion.sh`), n8n "RSS Content Ingestion" every 24 h |
| `validate_rss_feeds.py` | checked each feed and **wrote status back to table 745** | cron Sun 02:00 (`run_validation.sh`), n8n "RSS Feed Validation" weekly |
| `process_content_ai.py` | Groq summaries for table 746 | `run_ai_processing.sh`, not scheduled |
| `webhook_server.py` + `musemaniac-webhook.service` | unauthenticated HTTP on `0.0.0.0:5679`: `GET /ingest`, `/validate` ran the above with `--apply` | n8n |
| `n8n-workflows.json` | the two n8n workflows that called the webhook | — |

## Why it was retired

- Put on hold in `docs/NEWSLETTER_PLAN.md` (Part 2): the feeds were mostly
  general museum news, not museum tech.
- **Dead since February.** Table 746 was last written on 2026-02-08. Every run
  after that failed:
  - The scripts hardcode `BASEROW_URL = "http://77.42.40.207"` and ignore
    `.env`. Caddy redirects the bare IP to HTTPS, which has no certificate, so
    every call ends in an `SSLError`.
  - n8n's calls to the webhook on the public IP were blocked by ufw
    (`ETIMEDOUT 77.42.40.207:5679`).
- **Unsafe to "fix".** `validate_rss_feeds.py` PATCHes table **745**, which is
  `SOURCES_TABLE_ID`, the live sources table used by `collect_news.py`,
  `generate_newsletter.py`, `subscriber_app.py` and others. Correcting the URL
  would have restarted an 8-month-dead job writing into live data.
- The scripts hardcoded credentials in world-readable files: an old Baserow
  token ("museums", created 2026-02-03) and a copy of the live Groq key.

## What was done on the server (2026-10-13)

- The two cron lines were commented out, with a pointer to the archive. The
  Wednesday newsletter line is untouched.
- Both n8n workflows were unpublished, exported to the archive, and kept in
  n8n.
- `musemaniac-webhook` was stopped and disabled, and its unit file moved to the
  archive. Port 5679 is closed.
- The scripts were moved to the archive (`chmod 600`, directory `700`).
- Baserow tables 745 and 746 were **not touched**.

## Reviving any of it

Don't, as is. If the article digest returns, write it fresh in `scripts/`:

- read `BASEROW_URL` and `BASEROW_TOKEN` from `.env` like every other script
- never write to table 745
- don't expose an unauthenticated trigger
