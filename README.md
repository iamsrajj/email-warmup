# Resend Domain/Mailbox Warmup System

Gradually ramps outbound email volume to build sender reputation for a new
domain/mailbox before you start hammering real client inboxes with it.

## How warmup actually works (read this first)

1. **DNS auth must be correct first.** SPF, DKIM, DMARC all passing.
   No amount of "warmup" fixes broken authentication — run `dns_check.py`
   before anything else.
2. **Volume ramps slowly.** Day 1 = a handful of emails, not hundreds.
   `config.yaml`'s `ramp_schedule` controls this — tune it to your needs,
   but don't front-load it.
3. **Recipients should engage.** Emails to addresses that never open,
   reply, or that bounce/mark-spam actively hurt reputation. Real warmup
   uses seed inboxes that open and sometimes reply — either your own
   accounts checked via IMAP, or a dedicated warmup pool.
4. **Content should look human**, not templated/bulk. Plain text leaning,
   varied subject/body, no tracking-heavy HTML, no spammy words ("FREE",
   "ACT NOW", excessive links/caps).
5. **Watch bounce/complaint rates and stop if they spike.** This system's
   webhook listener + safety threshold in `warmup.py` does that
   automatically.

## Setup

```bash
pip install -r requirements.txt
```

1. In Resend: verify your sending domain, add SPF/DKIM/DMARC records it
   gives you, then run:

   ```bash
   python dns_check.py yourdomain.com
   ```

   until all three show green.

2. Copy the template and fill in your real values:

   ```bash
   cp config.example.yaml config.yaml
   ```

   Then edit `config.yaml` (never `config.example.yaml`):
   - `resend_api_key` (better: set `RESEND_API_KEY` env var instead)
   - `from_address` (must be on the verified domain)
   - `seed_accounts` — a handful of real inboxes across Gmail/Outlook/Yahoo
     you control, ideally set up to auto-open/occasionally reply
   - Tune `ramp_schedule` to how fast you want to scale

3. Set up the webhook listener so bounce/complaint data flows back in:

   ```bash
   uvicorn webhook_listener:app --host 0.0.0.0 --port 8000
   ```

   Then in Resend Dashboard → Webhooks, point an endpoint at
   `https://yourserver/webhook/resend`, subscribed to at least
   `email.bounced`, `email.complained`, `email.delivered`, `email.opened`.
   (Add Svix signature verification before exposing this publicly — see
   the comment in `webhook_listener.py`.)

4. Schedule the daily run via cron, e.g. once a day at 9am:
   ```
   0 9 * * * cd /path/to/resend_warmup && /usr/bin/python3 warmup.py >> warmup.log 2>&1
   ```

## Usage

```bash
python warmup.py --dry-run     # preview today's batch without sending
python warmup.py               # send today's batch
python warmup.py --status      # show current warmup day + bounce/complaint rates
```

## Auto-engagement for your 3 Gmail seed inboxes

`engage.py` logs into your Gmail seed accounts over IMAP, opens
(marks-read) unread warmup emails, and replies to a random subset —
this is what actually makes seed accounts help your reputation instead
of just sitting there unread.

**Per Gmail account, one-time setup:**

1. Turn on 2-Step Verification: `myaccount.google.com/security`
2. Generate an App Password: `myaccount.google.com/apppasswords` →
   choose "Mail" → use the 16-character password it gives you (not your
   normal Gmail password — IMAP login will fail without this).
3. Enable IMAP: Gmail Settings → **Forwarding and POP/IMAP** → Enable IMAP.

Then in `config.yaml`, fill in `gmail_seed_accounts` with your 3 emails
and their app passwords, and set `engagement_from_filter` to your
sending domain so it only touches warmup emails, not your real inbox.

**Run it on its own schedule**, separate from `warmup.py` — every 30-60
minutes via cron works well:

```
*/30 * * * * cd /path/to/resend_warmup && /usr/bin/python3 engage.py >> engage.log 2>&1
```

Running it frequently (rather than once right after sends) is what
gives the natural "checked my inbox a bit later" delay instead of an
instant, bot-like open right after send time.

```bash
python engage.py --dry-run   # preview what it would open/reply to
python engage.py             # actually process the 3 inboxes
```

## After warmup

Once you've plateaued at your target volume for ~1-2 weeks with healthy
bounce (<2-3%) and complaint (<0.1%) rates, you can start sending to real
client lists — but still ramp new large campaigns gradually, and keep
monitoring the same metrics indefinitely. Reputation is never "done,"
it's maintained.

## Files

- `config.yaml` — your real settings with actual keys
- `config.example.yaml` — safe placeholder template
- `warmup.py` — daily runner (the main script)
- `templates.py` — rotating email content
- `dns_check.py` — one-off SPF/DKIM/DMARC checker
- `webhook_listener.py` — receives Resend delivery events for the safety check
- `engage.py` — Gmail IMAP auto-open/auto-reply for seed inboxes
- `sends_log.jsonl` — one JSON line per email sent (auto-created, git-ignored)
- `events_log.jsonl` — one JSON line per Resend webhook event: bounces, complaints, opens (auto-created, git-ignored)
- `engagement_log.jsonl` — one JSON line per Gmail open/reply action (auto-created, git-ignored)
