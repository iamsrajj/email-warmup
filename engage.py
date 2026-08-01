"""
Auto-engagement for Gmail seed inboxes.

Logs into each of your 3 Gmail seed accounts via IMAP, finds unread
warmup emails from your sending domain, "opens" them (marks read,
after a randomized human-like delay), and replies to a random subset
of them via SMTP — using the SAME Gmail account it read from.

This is what makes seed accounts actually build sender reputation
instead of just being unread/ignored inboxes.

SETUP (per Gmail account):
  1. Turn on 2-Step Verification: myaccount.google.com/security
  2. Generate an App Password: myaccount.google.com/apppasswords
     (choose "Mail" as the app) -> use that 16-char password below,
     NOT your normal Gmail password.
  3. Confirm IMAP is enabled: Gmail Settings -> "Forwarding and POP/IMAP"
     -> Enable IMAP.
  4. Add the email + app password to config.yaml under gmail_seed_accounts.

Run this on a schedule too (e.g. every 30-60 min via cron) — NOT once
right after warmup.py sends, or your "opens" will cluster suspiciously
right after send time.

Usage:
    python engage.py                # process all configured Gmail seeds
    python engage.py --dry-run      # show what would happen, no changes
"""
import argparse
import email
import imaplib
import json
import os
import random
import smtplib
import time
from datetime import datetime
from email.header import decode_header
from email.mime.text import MIMEText

import yaml

CONFIG_PATH = "config.yaml"

REPLY_LINES = [
    "Thanks for the update — sounds good on my end.",
    "Got it, appreciate you keeping me posted.",
    "Makes sense, thanks for looping me in.",
    "Thanks! Will keep an eye out.",
    "Appreciate the note, talk soon.",
    "Noted, thanks for the heads up.",
]


def load_config():
    with open(CONFIG_PATH) as f:
        return yaml.safe_load(f)


def append_jsonl(path, record: dict):
    with open(path, "a") as f:
        f.write(json.dumps(record) + "\n")


def log_action(log_file, account, action, subject):
    append_jsonl(log_file, {
        "logged_at": datetime.now().isoformat(),
        "gmail_account": account,
        "action": action,
        "subject": subject,
    })


def decode_subject(raw_subject):
    if not raw_subject:
        return ""
    parts = decode_header(raw_subject)
    decoded = ""
    for text, enc in parts:
        if isinstance(text, bytes):
            decoded += text.decode(enc or "utf-8", errors="ignore")
        else:
            decoded += text
    return decoded


def process_account(cfg, account, dry_run=False):
    email_addr = account["email"]
    app_password = account["app_password"]
    from_filter = cfg.get("engagement_from_filter", "")
    reply_prob = cfg.get("reply_probability", 0.3)
    log_file = cfg["engagement_log_file"]

    print(f"\n[{email_addr}] Connecting via IMAP...")
    try:
        imap = imaplib.IMAP4_SSL("imap.gmail.com")
        imap.login(email_addr, app_password)
    except Exception as e:
        print(f"  ! IMAP login failed for {email_addr}: {e}")
        print("    Check: 2-Step Verification is ON and you're using an App Password, not your normal password.")
        return

    imap.select("INBOX")
    search_criteria = f'(UNSEEN FROM "{from_filter}")' if from_filter else "(UNSEEN)"
    status, data = imap.search(None, search_criteria)
    if status != "OK":
        print(f"  ! Search failed for {email_addr}")
        imap.logout()
        return

    msg_ids = data[0].split()
    print(f"  Found {len(msg_ids)} unread warmup email(s).")

    for msg_id in msg_ids:
        # Randomized human-like delay before "opening" — spreads engagement
        # out instead of instantly marking everything read.
        delay_min = cfg.get("open_delay_min_minutes", 5)
        delay_max = cfg.get("open_delay_max_minutes", 180)
        # NOTE: in a real cron-every-30-min setup you generally won't sleep
        # the full delay here (that would block the script for hours) —
        # instead this delay is meant to gate whether an item is "due" yet.
        # For simplicity this script processes what's unread now; run it
        # frequently and let natural cron-interval spacing provide the lag.

        status, msg_data = imap.fetch(msg_id, "(RFC822)")
        if status != "OK":
            continue
        raw_email = msg_data[0][1]
        parsed = email.message_from_bytes(raw_email)
        subject = decode_subject(parsed.get("Subject"))
        sender = parsed.get("From", "")

        if dry_run:
            print(f"  [DRY RUN] Would open: '{subject}' from {sender}")
            continue

        # Mark as read (the "open")
        imap.store(msg_id, "+FLAGS", "\\Seen")
        log_action(log_file, email_addr, "opened", subject)
        print(f"  Opened: '{subject}'")

        # Randomly reply to simulate real engagement
        if random.random() < reply_prob:
            reply_to_addr = email.utils.parseaddr(sender)[1]
            send_reply(email_addr, app_password, reply_to_addr, subject)
            log_action(log_file, email_addr, "replied", subject)
            print(f"  Replied to: {reply_to_addr}")

    imap.logout()


def send_reply(from_addr, app_password, to_addr, original_subject):
    reply_subject = original_subject if original_subject.lower().startswith("re:") else f"Re: {original_subject}"
    body = random.choice(REPLY_LINES)

    msg = MIMEText(body)
    msg["Subject"] = reply_subject
    msg["From"] = from_addr
    msg["To"] = to_addr

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(from_addr, app_password)
            server.sendmail(from_addr, [to_addr], msg.as_string())
    except Exception as e:
        print(f"  ! Reply failed from {from_addr} to {to_addr}: {e}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    cfg = load_config()
    accounts = cfg.get("gmail_seed_accounts", [])
    if not accounts:
        print("No gmail_seed_accounts configured in config.yaml.")
        return

    for account in accounts:
        process_account(cfg, account, dry_run=args.dry_run)
        time.sleep(random.uniform(2, 8))  # small gap between accounts

    print("\nDone.")


if __name__ == "__main__":
    main()
