# CLAUDE.md

## Safety Rules
- NEVER run send_newsletter.py or any script that sends real emails
- NEVER run scripts with --apply against production Baserow without explicit user approval
- NEVER commit straight to master — all work goes on a feature branch first
- Always run scripts in dry-run mode (no --apply) by default
- NEVER run git push without explicit user request (applies to both feature branches and master). Exception: docs-only changes (see Branching)

## Branching
- All new work goes on a feature branch off master
- Branch naming: feature/description, fix/description. Pick a name that covers the full scope of the branch — if you start with a narrow fix and end up bundling related commits (defensive fix + upstream hardening + docs), rename the branch (or open a new one) before merging so the name still describes the whole change.
- Merging to master: fast-forward only, after the feature branch is pushed and reviewed. "Merge to master" from the user authorizes a local ff-merge; a separate explicit instruction is needed before pushing master to origin.
- **Docs-only exception (added 2026-08-19):** commits that touch only documentation files (`nextstep.md`, `README.md`, `CLAUDE.md`, `docs/`) may be ff-merged to master and pushed to origin without asking. If a branch contains any code, template, or script change, the normal approval rules apply to the whole branch.
- Deploys to the VPS happen via scp, separately from the merge
- At the start of a session, check and tell the user which branch is currently active

## Newsletter Template Design
- **Dark mode / "white-on-white" rule:** every text-bearing element — `<td>`, `<span>`, **and `<a>`** — must carry an explicit `background-color` matching its section, on the *same element* as its `color:`. (Scope grew twice: `<td>`s in `fddc485`, spans in `979bdce`, and the last 14 anchors on 2026-08-28. As of then the template has **zero** unpaired elements; keep it that way.) This is the only thing that stops classic Word-engine Outlook for Windows desktop (and Windows Mail) from producing white-on-white — those clients run their own colour inversion and ignore `<style>` rules, so pairing background+text on one element makes the invert stay coherent. Section palette (redesign 2026-08-27): body + footer = `#F7F5F1` (warm paper, ink text — the footer is no longer a dark block), card panels (What's new box, News+Feedback band) = `#FAF9F6` with `#ddd8ce` hairline borders, ink = `#080229`, muted = `#5c5876`. Never set a cell's `color:` without its sibling `background-color:`, and keep both in the same section's palette.
- **Do NOT use `mso-color-alt`** — it's a real legacy Office property but does NOT control Outlook dark-mode inversion (confirmed against Litmus / Email on Acid / hteumeuleu / Microsoft's own docs). The old template sprinkled it everywhere as a placebo; it was removed 2026-06-10. Don't reintroduce it.
- Outlook.com / new Outlook / Outlook mobile dark mode is handled separately by the `[data-ogsc]/[data-ogsb]` rules in the `<head>` `<style>` block (only those clients inject those attributes). If you add a new section background, add a matching `[data-ogsc] ... { background-color: ... !important }` override there too, or webmail dark mode will show light cells behind forced-white text.
- Test dark mode after design changes: generate with `python generate_newsletter.py --test`, then send the test file explicitly with `python send_newsletter.py --input newsletter_email_test.html --test calle@callestenfelt.se --apply` (without `--input`, send picks the latest *dated* edition in `editions/`, not the `--test` output). Then view in **Outlook desktop on Windows with dark mode on** (the client the fix targets) — webmail/Apple Mail won't exercise the Word-engine path.

## Subscribe form bot protection
The `/subscribe` form has three layers against subscription-bombing (bots firing double-opt-in confirmation emails at third parties, which burns Resend quota and harms sender reputation). Since 2026-08-26 the `/feedback` form shares layers 1–2 (via the `bot_check_failed()` helper and the `_bot_fields.html` template partial — change them in those two places, not per-form), with a 1s minimum age instead of 3s because prefilled-rating one-click submits are legitimate:
1. **Honeypot** — hidden `company_website` field; if filled, the request is dropped silently (normal success page, no Baserow write, no email).
2. **Timing** — `form_ts` is an HMAC-signed render timestamp; submissions faster than 3s or older than 2h are dropped silently.
3. **Cloudflare Turnstile** — hard CAPTCHA gate, active only when `TURNSTILE_SITEKEY` + `TURNSTILE_SECRET` are set in `.env`. Privacy-friendly (no cookies), so it keeps the site's "no tracking, no cookies" promise. Fails closed (a Cloudflare outage briefly blocks signups rather than letting bots through).

All three layers are **live in production** (Turnstile enabled 2026-05-20; keys are in `/opt/musemaniac/.env`). To re-create or rotate the Turnstile widget/keys, follow `docs/turnstile-setup.md`.
- Cleanup: bot signups sit as `pending` rows in Baserow and never confirm. They're harmless (only `confirmed` rows are ever emailed), so cleanup is just tidiness. Two ways:
  - **Manual (Baserow UI):** filter the subscribers table to `status = pending`, sort by `subscribed_at`, select and delete. The filter guarantees confirmed subscribers can't be touched. Good for one-off, eyes-on cleanups (this is how the May 2026 bot spike was cleared).
  - **Script (for automation):** `python scripts/purge_pending_subscribers.py` lists stale pending rows (dry run, default >30 days; `--days N` to adjust); add `--apply` to delete. `--apply` against production needs explicit user approval per the safety rules. A 30-day cutoff intentionally keeps recent pending rows, so a fresh bot spike won't be purged until it ages out (or lower `--days`, accepting some risk to legit unconfirmed signups).

## Project
- Newsletter platform for museum tech
- Live at amusealot.com, sends real emails via Resend
- Baserow is the production database — treat writes with care

## Infrastructure
- VPS: `root@77.42.40.207`, SSH key: `~/.ssh/id_ed25519`
- Scripts live at `/opt/musemaniac/scripts/` on the VPS
- Deploy: run the PowerShell scp commands (no deploy.sh — no WSL on this machine)
- Python on the VPS: venv `/opt/musemaniac/venv`, built from `requirements.txt` (pinned; audit with `pipx run pip-audit -r requirements.txt`). The systemd unit and `run_newsletter.sh` use it; a missing/broken venv makes the pipeline fail loudly instead of falling back to the system python3 (which still holds old, unaudited packages). For manual runs on the VPS use `/opt/musemaniac/venv/bin/python scripts/…`, not `python3`. After changing `requirements.txt`, sync it: `deploy.sh` does this, or scp the file to `/opt/musemaniac/` and run `/opt/musemaniac/venv/bin/pip install -r /opt/musemaniac/requirements.txt`.
- Subscriber service (`musemaniac-subscriber`, since 2026-12-18): runs as the unprivileged system user `musemaniac` with systemd hardening (`ProtectSystem=strict`, `ProtectHome`, `NoNewPrivileges`, no capabilities; `systemd-analyze security` 4.3 OK). systemd reads `.env` as root, so `.env` stays `600 root`. Consequences: deployed files under `scripts/` must stay world-readable (scp from the Mac gives 644/755, fine), no directory there may be world-writable (three were `707` until 2026-12-18), and the app cannot write anywhere: if it ever needs to, add a `ReadWritePaths=` for that one path. The unit isn't in the repo; previous root version at `/root/musemaniac-subscriber.service.bak-nonroot`. The newsletter cron still runs as root.
- Cron: `0 7 * * 3` (every Wednesday 7AM) runs `cron_newsletter.sh` which calls `run_newsletter.sh --apply`
- Logs: two files per day, both useful:
  - `/opt/musemaniac/logs/newsletter_YYYY-MM-DD.log` (underscore) — written by `cron_newsletter.sh` via shell redirect; only the cron path writes here
  - `/opt/musemaniac/logs/newsletter-YYYY-MM-DD.log` (hyphen) — written by `run_newsletter.sh` via `tee -a`; both cron and manual runs write here
- Admin notifications: success/failure emails go to `calle@callestenfelt.se` via `notify_admin.py`
- Pipeline state files (all in `/opt/musemaniac/scripts/`, all gitignored): `news_etags.json` (RSS ETag cache), `editions/*.sent` (per-edition send markers, see recovery below), and `github_seen_events.json` + `github_seen_events_pending.json` (cross-edition GitHub dedup). The seen-events cache is deliberately two-phase: collection (`--apply`) writes only the *pending* file, and `run_newsletter.sh` commits it via `--commit-seen` **after the send succeeds** — don't "simplify" this into a collect-time write; that would burn collected events on a mid-pipeline failure and break the recovery re-run.
- `GITHUB_TOKEN` in `/opt/musemaniac/.env`: fine-grained PAT, "Public Repositories (read-only)" mode, expires annually. Rotate before expiry; a bad token now aborts the pipeline loudly (401 → SystemExit), but only after the cron has missed a send.

## Resource monitoring (Wednesday newsletter window)
`scripts/monitor_newsletter_resources.py` samples the shared VPS around the newsletter run, to see whether the run creates memory pressure and whether Ordfnatt (200 MiB container limit) has room to grow. It has its own root cron line and is never called by the pipeline; it only reads `/proc`, `/sys/fs/cgroup` (cgroup v2), `docker inspect` and the day's hyphen log (stage markers `[N/8] ...` only), stdlib only on the system `/usr/bin/python3`, and swallows its own errors, so it cannot affect the send.
- Cron: `55 6 * * 3 nice -n 19 ionice -c3 timeout 270m /usr/bin/python3 /opt/musemaniac/scripts/monitor_newsletter_resources.py >> /opt/musemaniac/logs/monitor.log 2>&1`. It samples from 06:55 until 5 min after `run_newsletter.sh` exits (stops after 40 min if no run appears; hard cap 4 h).
- Samples: host every 5 s (MemAvailable, swap used, pswpin/pswpout deltas, CPU, load), per group every 5 s (newsletter process tree RSS + CPU; subscriber service, `ordfnatt`, `baserow` from their cgroups: usage, usage minus inactive file cache = what `docker stats` shows, anon, limit, CPU, `oom_kill` counter), container restart/OOM state every 15 s. Timestamps are ISO with offset (VPS is UTC).
- Output: `/opt/musemaniac/monitoring/<start time>/` with `host.csv`, `groups.csv`, `docker.csv`, `stages.csv`, `summary.txt` (lowest MemAvailable and its stage, swap activity yes/no, peak memory and CPU per group with stage and % of limit, OOM kills, container restarts) and `summary.json`. Kept 180 days.
- Ordinary-play baseline (no newsletter): run it by hand, e.g. `nice -n 19 /usr/bin/python3 /opt/musemaniac/scripts/monitor_newsletter_resources.py --wait-minutes 60` samples for 60 min and writes the same summary (with the note "newsletter run not seen").
- Reading it: compare 2–3 Wednesdays. Ordfnatt near its limit while host MemAvailable stays comfortable and swap in/out stays ~0 supports raising the Ordfnatt limit; tight host RAM during the run → look at which group peaked in that stage.

## Recovering from a missed send
1. Read the failure email or the latest log to identify the failure mode.
2. **Bad GitHub token** (admin email mentions "401 Bad credentials" or `Sources with activity: 0` in logs):
   - Generate a new fine-grained PAT (Public Repositories, read-only) at https://github.com/settings/personal-access-tokens/new
   - `ssh root@77.42.40.207 "nano /opt/musemaniac/.env"` and replace `GITHUB_TOKEN=...`
   - Verify: `ssh ... 'set -a; . /opt/musemaniac/.env; curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer $GITHUB_TOKEN" https://api.github.com/user'` — expect `200`
3. SSH in and run manually: `cd /opt/musemaniac && ./scripts/cron_newsletter.sh`
   - **Sent-marker check:** each `--apply` send writes `scripts/editions/newsletter_email_YYYY-MM-DD.html.sent`. If the failed run sent 0 emails, the marker is removed automatically and the re-run just works. If it crashed mid-send (marker exists with no `send finished` line, or `sent=N` with N > 0), the send step refuses to re-run. Read the marker/log to see how far it got, then either fix and accept duplicates with `./scripts/run_newsletter.sh --apply --force` (re-sends to everyone, including the N already served — there is no per-subscriber resume), or send manually. `--force` also overrides the edition-date-is-today check, so only use it on the edition you mean to send.
4. If the cron itself didn't run, check for `^M` line endings: `grep -a newsletter /var/log/syslog | tail -5`
   - Fix: `crontab -l | sed 's/\r//' | crontab -`

## Recovering a missing archive entry
If a newsletter was sent but not registered in Baserow (e.g. ran locally):
1. `python scripts/register_past_edition.py YYYY-MM-DD`
2. `scp scripts/editions/newsletter_YYYY-MM-DD.html root@77.42.40.207:/opt/musemaniac/scripts/editions/`
