# Next steps

# HANDOFF 2026-12-18 ~12:55 UTC — two things running on the VPS, check their results

Branch: `feature/newsletter-resource-monitor` (rebased on `fix/venv-python`; neither pushed; both need
review → push → ff-merge, ask the owner first).

1. **Dry run of the review-fixed `run_newsletter.sh`** (5a61ee4, deployed by scp; previous copy at
   `/root/run_newsletter.sh.bak-23bc9b9`). Started ~12:24 UTC, no `--apply`. Results in `/tmp/dryrun-venv2.out`
   on the VPS. Pass = first line `Python: /opt/musemaniac/venv/bin/python`, no FATAL/Traceback, "Would send to"
   lines only, no `scripts/editions/*2026-12-18*` file, ends "Pipeline complete".
   Check: `ssh root@77.42.40.207 'pgrep -af run_newsletter.sh; grep -cE "FATAL|Traceback" /tmp/dryrun-venv2.out; grep -c "Would send to" /tmp/dryrun-venv2.out; tail -3 /tmp/dryrun-venv2.out; ls /opt/musemaniac/scripts/editions | grep 2026-12-18'`
2. **Resource sampler test** (`scripts/monitor_newsletter_resources.py`, spec in CLAUDE.md "Resource
   monitoring"). A test copy in `/tmp/montest/` is following that dry run and writes
   `/tmp/montest/out/2026-12-18T124703/summary.txt` ~60 s after it ends. NOTE: that test copy predates two
   fixes now in the branch (first sample's phase label; stage when started mid-run), so its first rows say
   `before` / empty stage. Early readings: Ordfnatt ~158 MiB working set of its 200 MiB limit (81%) before
   the newsletter touched anything; Baserow cgroup ~1.95 GiB of 2 GiB (≈1.6 GiB without file cache); host
   MemAvailable ~1.7 GiB, swap ~23 MiB used, no swap activity.
   Next: read the summary, sanity-check it, then ask the owner to (a) install the real script in
   `/opt/musemaniac/scripts/` and (b) add the cron line from CLAUDE.md to root's crontab (not done yet).
   Afterwards `rm -rf /tmp/montest`.

# Security: Flask/Werkzeug fix and a venv — DONE ON THE VPS 2026-12-18 (branch merge left)

Approved 2026-12-18 (cross-project routine: `~/.claude/notes/security-routine.md`). The live subscriber app
had Flask 3.1.2 / Werkzeug 3.1.5 (advisories; fixed in 3.1.3 / 3.1.9) from system-wide pip.

Done 2026-12-18:
- `python3.10-venv` installed; venv `/opt/musemaniac/venv` built from `requirements.txt` (copied to
  `/opt/musemaniac/requirements.txt`). All scripts import cleanly with the venv's python.
- systemd `musemaniac-subscriber`: `ExecStart=/opt/musemaniac/venv/bin/python ...` (old unit at
  `/root/musemaniac-subscriber.service.bak-20261218`). Restarted; running process is the venv python with
  Flask 3.1.3 / Werkzeug 3.1.9; `/`, `/about`, `/archive`, `/privacy`, `/sources` answer 200, the form on `/`
  renders with its bot fields (`/subscribe` is POST-only, so a GET 404 is normal); journal clean.
- `run_newsletter.sh` (branch `fix/venv-python`, 23bc9b9, deployed by scp; old copy at
  `/root/run_newsletter.sh.bak-20261218`) runs every step with the venv python when it exists and logs
  `Python: ...`. Full dry run on the VPS (no `--apply`) passed end to end on the venv: exit 0, "Would send"
  only, no edition/.sent marker written. So the Wednesday 2026-12-23 cron is already checked.
- System-wide pip still has the old Flask/Werkzeug. The service and the cron path no longer use them, but a manual
  `python3 scripts/…` on the VPS would; CLAUDE.md now says to use the venv's python for manual runs.
- Code review fixes (same branch): a missing/broken venv on the VPS now fails the pipeline loudly (failure email)
  instead of falling back to system python3; the failure email falls back to system python3 if the venv's fails;
  `deploy.sh` syncs `requirements.txt` into the venv. NOT yet deployed: the VPS runs 23bc9b9's version.

Left:
1. Push / review / ff-merge `fix/venv-python` (it is already deployed, so master should catch up).
   Master's 37c0f4d (requirements.txt) + 36dd57f were pushed 2026-12-18.
2. Optional: after Wednesday's send, check the log's first line says `Python: /opt/musemaniac/venv/bin/python`.
3. Later, separate: run the app as a non-root user.

# Redesign 2026-08-28 — site + newsletter — LIVE

The "Placard / Rammetto One" redesign (design canvas:
https://claude.ai/code/artifact/23f1a203-1074-4bfd-a08d-888dad3489bf) is
**merged, deployed, and live** as of 2026-08-28.

**Site** (`feature/site-redesign`, `2d8e50e` + `e0f29da` + `7f529de`):
new `base.html` design system — Rammetto One display + Archivo body,
warm paper `#F7F5F1` / card `#FAF9F6` / ink `#080229`, real dark mode
via `prefers-color-scheme`, visible desktop nav with a mobile-only
hamburger drawer, dotted-ink perforation rules framing header and
footer, ticket-punch link underlines, hard-shadow button hovers. All 15
web templates restyled; the old 520px email-width column is gone.

**Email** (`feature/email-redesign`, `6c677aa` + `eb17346`): numbered
small-caps section headers replace the emoji, same warm palette,
weekly-first numbers with the corpus size demoted to a footnote,
compact one-row rating, light ruled footer instead of the dark block,
and the confirmation/reminder CTA is now an OUTLINED ink-on-paper
button. CLAUDE.md's newsletter palette line is updated to match.

Both branches were `/code-review high`'d and all 20 findings fixed
before merge (two follow-up commits, one per branch).

**Design system rules that now bind future work:**
- No inverted text in either theme — light never puts light text on a
  dark ground, dark never the reverse. Buttons are outlined, not filled.
- Perforation (4px dotted ink) frames the page; solid rules structure
  content within it.
- The wordmark is Arial bold, `-2px` tracking, identical on site and in
  email. Rammetto One is display-only (headlines, numerals, section
  heads) and never used for UI or body text.

**Deployed 2026-08-28** to `/opt/musemaniac/scripts/`: `subscriber_app.py`,
`generate_newsletter.py`, `templates/{newsletter.html.j2,
confirmation_email.html, reminder_email.html}`, all of `templates/web/`,
and the **new** `static/fonts/` directory with four `.woff2` files.
Originals backed up to `.bak-20260828-redesign/`. 28 files verified by
checksum against local, compiled on the server's Python 3.10, service
restarted, and all routes smoke-tested (200s, fonts served with
`max-age=31536000`, 404 page intact).

**Fonts are self-hosted deliberately** — a Google Fonts `<link>` would
send every visitor's IP to Google and quietly break the site's "no
tracking" promise. Any future font change must ship the `.woff2` files
to `static/fonts/` AND add them to the `STATIC_FILES` whitelist in
`subscriber_app.py`, or the page silently falls back to Arial.

**Dark-mode regression check (2026-08-28):** the redesign was audited
against the invariants from `fddc485` / `979bdce` / `b804a20` by
rendering the pre-redesign and post-redesign templates from the same
fixture and diffing background/colour pairing per element type. Result:
`<td>` 0 unpaired before and after, `<span>` 0 before and after,
`mso-color-alt` absent in both, rating anchors still inside their cells
with padding on the `<td>`. **Nothing was undone.** The audit did
surface a pre-existing gap — 21 rendered `<a>` tags had never been
paired — which was then fixed (`2f3fe28`), so the template now has zero
unpaired elements of any type. Verified against the real server render
(190 styled elements) after deploy.

**Still open:** the Outlook-on-Windows dark-mode eyeball test for the new
email palette — see item 2 below, which now carries the updated
confirmation-button expectation. Note this is the FIRST time the anchors
will be exercised in the Word engine, since the Phase 5 test was never
run either.

# Code review round 2: fix plan (August 2026)

A second multi-agent code review (2026-08-26, three parallel reviewers:
newsletter / site / pipeline) produced 58 findings (7 high, 21 medium,
30 low). **The durable, ordered fix plan lives in
`docs/review-2026-08-26-plan.md`** — seven phases, each its own feature
branch, with per-item checkboxes and a progress log. The full findings
report is `docs/review-2026-08-26.html`. Work from the plan file, not from
this section; this entry is just the pointer so the plan survives context
clears.

**The August 2026 review fix plan is COMPLETE** — all seven phases done,
merged, deployed, and pushed to origin as of 2026-08-27. Only the four
manual items below remain, each with its full step-by-step guide.

## Open — step-by-step guide for the remaining manual work

### 1. Create the `ai_title` column — DONE 2026-08-27

- [x] Created in the Baserow UI (field 7299, long_text) and verified:
      `score_news.py --baserow-only` resolves it by name with no
      "no ai_title column" note. English titles start persisting with the
      2026-09-02 send.
- [ ] After the next send, spot-check a non-English tier 1/2 article row:
      it should have an English title in `ai_title` next to `ai_summary`.

### 2. Outlook dark-mode eyeball test (needs the Windows machine)

**Now covers the 2026-08-28 redesign palette**, not just the Phase 5
pairing work — the whole email changed colour, so this test matters more
than it did before. Checklist below updated accordingly.

- [ ] Generate and send the test edition from the VPS:
  ```
  ssh root@77.42.40.207
  cd /opt/musemaniac/scripts && set -a; . ../.env; set +a
  python3 generate_newsletter.py --test
  python3 send_newsletter.py --input newsletter_email_test.html --test calle@callestenfelt.se --apply
  ```
  `--input` matters — without it, send picks the latest *dated* edition,
  not the test file.
- [ ] View in **Outlook desktop on Windows with dark mode on** (webmail /
      Apple Mail won't exercise the Word-engine path). Checklist:
      - No white-on-white or dark-on-dark anywhere — especially the
        weekly numbers, most-active list, tool watch, and the footer
        (which is now LIGHT with a ruled top, not a dark block).
      - Numbered section headers (`01  SPOTLIGHT`): both the number and
        the label readable, and the 3px rule under them visible.
      - Rating row: the five bordered number cells must still read as
        boxes (their borders are on the `<td>`s), and tapping one opens
        the feedback page with that rating prefilled.
      - "What's new" box: readable on the `#FAF9F6` card, including any
        links inside it (those get their background inlined by
        `generate_newsletter.py`, so a mismatch shows up here first).
- [ ] Also check **Outlook.com / Outlook mobile** dark mode (the
      `[data-ogsc]` path, different from the desktop Word engine): the
      rating borders, the masthead/footer rules, and the hairlines all
      have their own overrides now — confirm none of them vanish.
- [ ] Optional: subscribe on amusealot.com with a test address and view
      the **confirmation email** in the same Outlook — the "Confirm
      Subscription" button must be clearly visible and clickable.
      Expectation depends on what is deployed: BEFORE the email redesign
      deploys it is a dark button with light text; AFTER, it is an
      OUTLINED ink-on-paper button whose text is underlined (the
      underline is deliberate insurance — Word-engine dark mode may
      swallow the border, and the underlined bold uppercase text must
      still read as the action). Confirm + unsubscribe afterwards (or
      delete the pending row in Baserow) to clean up.

### 3. Watch the Wednesday send (2026-09-02, 07:00)

First cron run on the whole Phase 2–7 stack (sent marker, URL-only dedup
+ seen-events cache, http(s) guards, 102KB auto-tighten, paginated
feeds/403 taxonomy/batched scoring, shared client + masked logs).

- [ ] **Wednesday morning:** expect exactly one admin email — a *success*
      email ("Newsletter sent … N email(s) sent"). On a *failure* email
      (or two — that itself would be a bug worth reporting), follow
      CLAUDE.md "Recovering from a missed send": read the log tail, fix
      the cause, then
      `ssh root@77.42.40.207 "cd /opt/musemaniac && ./scripts/cron_newsletter.sh"`.
- [ ] **Eyeball the edition** (inbox or amusealot.com/archive):
      - No repeated GitHub events from the 2026-08-26 edition (dedup +
        seen-events cache should remove them).
      - Possibly *more* GitHub events than usual — pagination now sees
        past 30 events per feed.
      - Non-English news items with English titles, if item 1 was done
        before Wednesday.
- [ ] **Log spot-check** (optional):
      `ssh root@77.42.40.207 "tail -50 /opt/musemaniac/logs/newsletter-2026-09-02.log"`
      — send lines should show masked addresses (`ca***@domain` + row
      id), and logs older than 30 days start disappearing from
      `/opt/musemaniac/logs/` over the coming weeks.

### 4. Real-client unsubscribe check (low priority, when occasion arises)

- [ ] From a real newsletter in a real mail client: click **Unsubscribe**
      in the footer → expect a confirmation page with a button (not an
      instant unsubscribe) → the button completes it.
- [ ] Also confirm the mail client's native unsubscribe affordance
      (Gmail's one-click, RFC 8058 POST) still works.
- [ ] Re-subscribe afterwards if the test used your real address.

## Done

- [x] Phase 0 (2026-08-26): send verified clean (59/59, 0 errors) and
      Baserow score write-backs confirmed on all 52 new rows; subscriber
      app runs as a single process (no gunicorn), so no multi-worker
      signup loss. `FORM_SECRET` was confirmed missing, then **fixed the
      same day** (user ran the one-liner; verified: 64-hex value in `.env`,
      backup at `.env.bak-20260826`, service restarted with the secret in
      its environment, live form renders with bot-protection fields).
- [x] Phase 1 (2026-08-26): all 7 items done on `fix/silent-failures`
      (`1317844`) — loud failures for zero-sent/error sends, dry-run no
      longer saves ETags, partial Baserow fetches abort, LLM score
      validation/coercion, dropped-batch-item accounting, Groq 5xx retry.
      **Merged to master (`ef5c94b`) and deployed to the VPS the same day**
      (originals backed up to `/opt/musemaniac/scripts/.bak-20260826/`);
      verified compiling on the server. Pushed to origin with Phase 2.
- [x] Phase 2 (2026-08-26): implementation (`6608d96`) — generate dry-run
      mode, edition-row dedup, send marker + `--force`, unsubscribe hard
      errors, stale-date refusal, reminder timezone fix — plus all 10
      review follow-ups (`1c91f6d`): marker auto-removal on zero-sent runs,
      `--force` through `run_newsletter.sh`, dry runs rehearse this week's
      edition via `--input`, reminder send-then-PATCH with retry, edition
      lookup fall-through + filtered GET, single `apply` boolean,
      marker-based success-email count, tokenless rows skip+warn (exit 0).
      **Merged to master (`1c91f6d`) and deployed to the VPS the same day**
      (originals in `/opt/musemaniac/scripts/.bak-20260826-phase2/`;
      verified compiling on the server). Master pushed to origin
      2026-08-26 (`ecc1c8c`, covering Phases 1+2).
- [x] Phase 3 (2026-08-26): dedup identity on `fix/dedup-hash`
      (`11741c9` + follow-ups `a905dfa` after a 10-finding /code-review) —
      URL-only content hash with URL-derived hashes from stored Baserow
      rows as the migration (no Baserow writes, legacy formula deleted);
      GitHub cross-edition dedup via a seen-URLs cache with a two-phase
      pending/commit-at-send-success design; shared `json_cache.py` with
      atomic writes. **Merged, deployed (originals in
      `.bak-20260826-phase3/`), and pushed to origin the same day.**
- [x] Phase 4 (2026-08-26): site hardening on `fix/site-hardening`
      (`d61ed94` + follow-ups `04a0935` after a 10-finding /code-review
      recovered from a stalled review agent) — ProxyFix + loopback bind so
      rate limits see real client IPs (no Caddy change needed, v2.10
      defaults strip client XFF); unsubscribe GET→confirm-page/POST split
      (RFC 8058 one-click intact); feedback honeypot+timing via shared
      helper/partial; double-submit dedup with delete-404 tolerance;
      Cloudflare named in privacy + no remoteip to Turnstile; byte-wise
      compare_digest; http(s)-only URL guard at collect + render; real 404
      page; purge `--days>=1`; paginated token lookup. **Merged, deployed
      (4 scripts + 6 templates, originals in `.bak-20260826-phase4/`,
      service restarted on 127.0.0.1, live smoke tests green), and pushed
      to origin the same day.**
- [x] Phase 5 (2026-08-26): email dark mode on `fix/email-dark-mode`
      (`979bdce` + follow-ups `b804a20` after a 10-finding /code-review) —
      same-element bg+color pairing across all three email templates
      (newsletter, reminder, confirmation) with corrected `[data-ogsc]`
      pinning in both directions; rating rows made clickable in Word-engine
      Outlook (anchor inside the cell, padding on the td); 102KB Gmail gate
      auto-tightens `section_cap` 4→1 then fails loudly, with tool watch +
      individual creators now cappable ("see all" links) and
      `latest_news.json` on a fixed cap; `split('/')[-1]` guards; regex
      whats_new link styling with per-token stat gating. **Merged and
      deployed same day (generate_newsletter.py + 3 templates, originals in
      `.bak-20260826-phase5/`, compile + checksums + real-data dry-run
      verified on VPS) and pushed to origin the same day. Outlook dark-mode
      eyeball still pending.**
- [x] Phase 6 (2026-08-26/27): pipeline coverage on `fix/pipeline-coverage`
      (`6aa2f88` + follow-ups `10297da` after a 10-finding /code-review +
      3.10 hotfix `cffaa92`) — GitHub 403/429 taxonomy with Retry-After,
      15-min wait cap, and a distinct-owner systemic-abort threshold;
      date-stopped pagination for event feeds and new repos; all scoring in
      batches of 5; prompt-injection markers + sanitizer + output caps via
      new shared `llm_shared.py` (also absorbs the duplicated
      groq_request); server-side recovery filters (tier empty AND
      date-window-or-empty) with loud 400 abort; ai_title resolved by name
      and written in its own PATCH. **Merged, deployed 2026-08-27
      (3 scripts + llm_shared.py, originals in `.bak-20260827-phase6/`,
      compile on VPS Python 3.10 + read-only smoke verified), and pushed.
      ai_title column still to be created in the Baserow UI.**
- [x] Phase 7 (2026-08-27): housekeeping on `fix/review-lows` (`d83480a` +
      follow-ups `02d22d0` after a 10-finding /code-review, incl. one
      reproduced set -E/SENT_COUNT bug) — remaining HTTP timeouts;
      run_newsletter.sh `set -E` + tee-race fix + real 30-day log pruning;
      new `baserow_config.py` (single-source table/field ids, 7 importers)
      and `baserow_client.py` (shared row CRUD — subscriber_app, purge,
      send scripts, collectors all ported; closes Phase 4's deferred
      dedup); email masking (`ca***@domain` + row id) in pipeline logs;
      explicit release-truncation flag; cron_newsletter.sh in the repo,
      restructured to log .env failures instead of dying silently.
      **Merged, deployed 2026-08-27 (18 files checksum-verified, originals
      in `.bak-20260827-phase7/`, service restarted, live routes 200,
      dry-runs clean), and pushed. This completes the review plan.**

---

Living checklist of follow-ups after the May 2026 subscription-bombing defense
work. The core fix is **done**: three-layer bot protection (honeypot + timing +
Cloudflare Turnstile) is live in production, Turnstile was enabled and verified on
2026-05-20, and the stale `pending` bot rows were cleared manually from Baserow.

## Open

- [ ] **Verify the attack is blocked (give it a few days).** Bot signups should
      drop sharply.
  - Cloudflare → Turnstile widget page shows challenge / solve / block counts.
  - Baserow: daily `pending` signups should fall back toward the normal 1–5/day
    (vs. the 12 / 54 / 26 / 22 spike on May 17–20).
- [ ] **Automate pending-row cleanup (optional).** Add a VPS cron to run
      `python scripts/purge_pending_subscribers.py --apply` (e.g. monthly, default
      30-day cutoff) so stale rows never pile up again.

## Done

- [x] Diagnosed subscription-bombing attack (May 17–20 2026 spike, ~100 stuck
      `pending` rows).
- [x] Added honeypot + signed timing token + Cloudflare Turnstile to `/subscribe`.
- [x] Merged to master, deployed to VPS, restarted `musemaniac-subscriber.service`.
- [x] Enabled Turnstile in production (keys in `/opt/musemaniac/.env`); verified
      the widget renders on the public site.
- [x] Cleared stale `pending` bot rows from Baserow (manual, filtered by status).
- [x] Updated docs: `CLAUDE.md`, `docs/turnstile-setup.md`, `README.md`,
      `.env.example`.
- [x] **Housekeeping:** added `scripts/latest_news.json` to `.gitignore`
      (generated runtime artifact; no longer clutters `git status`).

---

# Newsletter: Outlook Windows dark-mode white-on-white (June 2026)

Users on **classic Outlook for Windows desktop** (Word rendering engine) reported
white-on-white body text in dark mode. Root cause: the template's dark-mode
defenses didn't reach that client — `mso-color-alt` is an inert no-op for
inversion, `[data-ogsc]/[data-ogsb]` are only injected by Outlook.com/new
Outlook/mobile, and `meta color-scheme` is ignored by the Word engine. Outlook
ran its own per-element colour inversion and desynced text from its inherited
background. **Fix:** pair an explicit `background-color` with `color` on every
text cell (same element) so the invert stays coherent — worst case is a readable
dark render, not white-on-white. Removed the inert `mso-color-alt` everywhere.
Details in `CLAUDE.md` → Newsletter Template Design.

## Open

- [ ] **Watch the next Wednesday `0 7 * * 3` send** and the admin success email
      to confirm the live edition renders correctly.

## Done

- [x] Diagnosed Outlook dark-mode behaviour; confirmed `mso-color-alt` is a
      no-op and `[data-ogsc]` never reaches the Word engine.
- [x] Reworked `newsletter.html.j2` to pair background+text per cell; removed
      `mso-color-alt` from the template and `generate_newsletter.py`.
- [x] Verified with a real test send to an affected user (Outlook desktop, dark
      mode) — body and lavender News panel readable.
- [x] Merged to master; rewrote the CLAUDE.md Newsletter Template Design rule.
- [x] Deployed to VPS (scp'd `newsletter.html.j2` + `generate_newsletter.py`;
      backed up the old template to `.bak`; verified on the server —
      `mso-color-alt` count `0`, `background-color` count `76`).

---

# Code review & hardening (June 2026)

A multi-agent code review (every high-impact finding verified against source)
surfaced a batch of bugs and improvements. Fixes are done on the
`fix/review-hardening` branch — commits `0df9de7` (P0+P1) and `9477406` (P2).
**Merged to master and deployed to the VPS on 2026-06-10** (master at `9c1c51d`,
pushed to origin).

## Open

- [ ] **Watch the next `0 7 * * 3` send** to exercise the new degraded-scoring
      guard: a Groq outage now aborts the run (non-zero exit → admin failure
      email) instead of silently shipping a near-empty edition.

## Done

- [x] **P0** — `send_newsletter.py --test` without `--apply` now dry-runs instead
      of sending a real email; enabled Jinja autoescaping for the email template
      (its `.j2` name had silently disabled `select_autoescape(["html"])`, so RSS
      titles / AI summaries rendered raw).
- [x] **P1** — added request timeouts to every Baserow/Resend/GitHub call in the
      web app + pipeline; both AI scorers now exit non-zero when a large fraction
      of items fail to score; guarded the Baserow writes in `/subscribe`,
      `/confirm`, `/unsubscribe` so a Baserow blip yields a friendly page, not a 500.
- [x] **P2** — deduped GitHub event extraction (`_extract_event`); removed dead
      `parse_rss_date` / `find_row_by_field`; rate-limited `/confirm` +
      `/unsubscribe`; added input length caps + `MAX_CONTENT_LENGTH`; enricher
      aborts on a GitHub 401; escaped the admin notification; dated-edition glob
      guard; `run_newsletter.sh` forwards only `--apply` to the send scripts.
- [x] Verified: all changed files byte-compile; autoescape proven end-to-end (a
      `<canvas>` title escapes to `&lt;canvas&gt;`); the `_extract_event` refactor
      is unit-checked; `bash -n run_newsletter.sh` clean.
- [x] Pushed `fix/review-hardening`, ff-merged to master, pushed master to origin
      (`9c1c51d`), and deployed all 11 changed scripts to
      `/opt/musemaniac/scripts/` — restarted `musemaniac-subscriber.service`
      (active; live form still shows honeypot + timing token + Turnstile).

---

# Groq summary style: drop redundant audience-relevance framing (June 2026)

The Groq/Llama 3.3 summaries and spotlight kept tacking on sentences like
"this is highly relevant to museum professionals working with digital
humanities" — pure redundancy, since the whole newsletter is already for that
audience. Root cause: the prompts literally asked the model to explain "why it
matters for the museum community" / "what makes this article valuable", so it
obliged. **Fix:** removed those asks and added an explicit anti-editorializing
rule (with a negative example) to the prompts. Done on `fix/groq-summary-style`,
commit `b702f40`. **Merged to master, pushed to origin, and deployed to the VPS
on 2026-06-24.** Takes effect on the next `0 7 * * 3` send.

## Open

- [ ] **Eyeball the next Wednesday send** to confirm the live copy reads clean.
      Residual editorializing is ~15% of summaries and mild ("improves
      functionality"-style tails) — acceptable, but worth a glance.

## Done

- [x] `score_newsletter_content.py`: added a WRITING STYLE rule (with a BAD/GOOD
      example) to the shared system prompt; reworded the spotlight prompt to drop
      "why it matters / who can benefit".
- [x] `score_news.py`: reworded `generate_english_summary` to describe what the
      article reports instead of "what makes it valuable".
- [x] Verified by dry-run against the latest local data: the egregious pattern is
      gone (spotlight + most summaries purely descriptive); the leak rate fell
      from ~25% to ~15%, with the remainder mild rather than audience-relevance
      framing.
- [x] ff-merged to master (`b702f40`), pushed to origin, scp'd both scripts to
      `/opt/musemaniac/scripts/` (verified: new prompt text present, both
      `py_compile` clean).

---

# Groq model migration: llama-3.3 → gpt-oss-120b (August 2026)

The 2026-08-19 pipeline run failed (exit 1): every scoring batch got a 404 from
Groq and all 46 articles landed in tier 3, tripping the degraded-scoring guard.
Root cause: Groq decommissioned `llama-3.3-70b-versatile` on 2026-08-16 (they
had emailed a deprecation notice). **Fix:** switched both scorers to the
recommended replacement `openai/gpt-oss-120b`; since gpt-oss is a reasoning
model that spends completion tokens on reasoning before the answer, raised
`max_tokens` 2000 → 4000 and set `reasoning_effort: "low"`. Response parsing
needed no changes (final answer still arrives in `message.content`; JSON mode
supported). Done on `fix/groq-model-migration`, commit `ba53435`. **Merged to
master, pushed to origin, and deployed to the VPS on 2026-08-19**; pipeline
rerun manually the same day.

## Open

- [ ] **Confirm the 2026-08-19 manual rerun finished clean** (admin email /
      `logs/newsletter-2026-08-19.log`): no 404s, tier distribution not 46/46
      tier 3.
- [ ] **Watch the next `0 7 * * 3` send and eyeball tier calibration.**
      gpt-oss-120b may score stricter/looser than Llama 3.3 — if tier 1/2
      counts look unusual across an edition or two, recalibrate the scoring
      prompts (quality tweak, not a reliability issue).
- [ ] **Also re-check the summary style rule** (previous section's open item)
      under the new model — the anti-editorializing prompt was tuned against
      Llama 3.3.

## Done

- [x] Diagnosed the 404s: model decommissioned, not an outage — verified
      against Groq's live model list (`llama-3.3-70b-versatile` gone,
      `openai/gpt-oss-120b` is a production model, $0.15/M input).
- [x] `score_news.py` + `score_newsletter_content.py`: `GROQ_MODEL` →
      `openai/gpt-oss-120b`, `max_tokens` 4000, `reasoning_effort: "low"`.
- [x] Live-tested the new model with the production key from the VPS: HTTP 200,
      answer in `message.content`, reasoning in a separate field the scripts
      never read (27/38 completion tokens were reasoning — hence the bump).
- [x] Updated stale "Llama 3.3" mentions in `README.md`,
      `docs/NEWS_ARTICLES.md`, and the public `about.html`; left historical
      notes in `nextstep.md` / `NEWSLETTER_PLAN.md` as-is.
- [x] Pushed `fix/groq-model-migration`, ff-merged to master (`ba53435`),
      pushed master to origin, scp'd both scorers to
      `/opt/musemaniac/scripts/`, and reran the pipeline manually.
- [x] Confirmed the Wednesday cron needs no change — the model name lived only
      inside the two deployed scripts.

---

# News pipeline: Baserow registry + failed-run recovery (August 2026)

Post-mortem of the 2026-08-19 rerun found the news section mostly missing:
the failed morning run had collected 46 articles and persisted feed ETags,
so the rerun's conditional GETs skipped unchanged feeds and overwrote
`news_articles.json` with only 11 articles. Root cause was structural: the
pipeline ran `collect_news.py`/`score_news.py` **without `--apply`** (always
had), so articles/scores never reached Baserow — which also silently disabled
content-hash dedup every week (editions could repeat items from the previous
edition's 14-day window; only the ETag cache limited it). **Fix** (branch
`fix/news-baserow-pipeline`): pipeline now forwards `--apply` to collect+score;
`collect_news` captures the Baserow row id on insert (and saves JSON after the
insert) so `score_news` can write scores back; `score_news` recovers recent
tier-empty Baserow rows into its batch (plus a `--baserow-only` recovery flag),
so a failed-then-rerun cycle self-heals. The 46 missed articles need no manual
recovery: the 14-day window re-collects them next Wednesday and they become
candidates for the 2026-08-26 edition.

## Open

(none — closed 2026-08-26, see Done)

## Done

- [x] Verified the failure chain in logs: morning run "Saved 46 articles" +
      "DRY RUN MODE" on the collect step; rerun "Saved 11 articles" (ETag 304s).
- [x] `score_news.py`: fetch recent tier-empty Baserow rows and merge into the
      scoring batch; `--baserow-only` flag; deployed to VPS and live-tested
      (dry run found/scored the 1 genuinely unscored row).
- [x] `run_newsletter.sh`: forward `--apply` to `collect_news.py` and
      `score_news.py` (user-approved production Baserow writes).
- [x] `collect_news.py`: stamp `article["id"]` from the insert response; save
      Baserow before the JSON so ids reach `score_news` — without this every
      row stays tier-empty and recovery re-includes all articles weekly.
- [x] Decided against a manual recovery run now: inserting the missed articles
      into Baserow today would dedup them **out** of the 2026-08-26 edition.
- [x] **2026-08-26 send verified** (first run on the new `--apply` paths):
      59/59 sent, 0 errors, edition registered (Baserow row 44), 52 articles
      inserted and all 52 got relevance+tier written back (1/5/46 across
      tiers; ai_summary correctly absent — the only tier-1 was English).
