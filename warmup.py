"""
Resend domain/mailbox warmup runner — no database, flat-file logging only.

Run this once per day (via cron). It:
  1. Figures out what "warmup day" you're on (persisted in a state file).
  2. Looks up how many emails to send today from the ramp schedule.
  3. Checks recent bounce/complaint rates (from events_log_file, written by
     webhook_listener.py) and PAUSES automatically if they're too high.
  4. Sends that many emails, spread randomly across your sending window,
     to a rotating subset of your seed accounts, with varied content.
  5. Appends every send as one JSON line to sends_log_file.

Usage:
    python warmup.py                # run today's batch (blocks until done)
    python warmup.py --dry-run       # show what would be sent, don't send
    python warmup.py --status        # print current day + stats and exit
"""
import argparse
import json
import os
import random
import time
from datetime import datetime, date, time as dtime, timedelta

import resend
import yaml

from templates import random_subject, random_body

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.yaml")


def load_config():
    with open(CONFIG_PATH) as f:
        cfg = yaml.safe_load(f)
    cfg["resend_api_key"] = os.environ.get("RESEND_API_KEY", cfg["resend_api_key"])
    return cfg


def load_state(state_file):
    if os.path.exists(state_file):
        with open(state_file) as f:
            return json.load(f)
    return {"start_date": date.today().isoformat(), "last_run_date": None}


def save_state(state_file, state):
    with open(state_file, "w") as f:
        json.dump(state, f, indent=2)


def warmup_day_number(state):
    start = date.fromisoformat(state["start_date"])
    return (date.today() - start).days + 1


def volume_for_day(ramp_schedule: dict, day: int) -> int:
    days = sorted(ramp_schedule.keys())
    chosen = days[0]
    for d in days:
        if d <= day:
            chosen = d
        else:
            break
    return ramp_schedule[chosen]


def append_jsonl(path, record: dict):
    with open(path, "a") as f:
        f.write(json.dumps(record) + "\n")


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    records = []
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def recent_bounce_and_complaint_rate(cfg, lookback_days):
    cutoff = datetime.now() - timedelta(days=lookback_days)

    sends = read_jsonl(cfg["sends_log_file"])
    recent_sends = [
        s for s in sends
        if datetime.fromisoformat(s["sent_at"]) >= cutoff
    ]
    sent_count = len(recent_sends)
    if sent_count == 0:
        return 0.0, 0.0

    events = read_jsonl(cfg["events_log_file"])
    recent_events = [
        e for e in events
        if datetime.fromisoformat(e["received_at"]) >= cutoff
    ]
    bounces = sum(1 for e in recent_events if e.get("event_type") == "email.bounced")
    complaints = sum(1 for e in recent_events if e.get("event_type") == "email.complained")

    return (bounces / sent_count) * 100, (complaints / sent_count) * 100


def random_times_in_window(n, start_str, end_str):
    today = date.today()
    start_t = dtime.fromisoformat(start_str)
    end_t = dtime.fromisoformat(end_str)
    start_dt = datetime.combine(today, start_t)
    end_dt = datetime.combine(today, end_t)
    span = (end_dt - start_dt).total_seconds()
    offsets = sorted(random.uniform(0, span) for _ in range(n))
    return [start_dt.timestamp() + o for o in offsets]


def send_one(cfg, warmup_day, to_address, dry_run=False):
    subject = random_subject()
    sender_first_name = cfg["from_name"].split()[0]
    body = random_body(sender_first_name)

    if dry_run:
        print(f"[DRY RUN] Would send to {to_address} | Subject: {subject}")
        return

    params = {
        "from": f"{cfg['from_name']} <{cfg['from_address']}>",
        "to": [to_address],
        "subject": subject,
        "text": body,
    }
    status = "sent"
    resend_id = None
    try:
        result = resend.Emails.send(params)
        resend_id = result.get("id")
    except Exception as e:
        status = f"error: {e}"
        print(f"  ! Failed sending to {to_address}: {e}")

    append_jsonl(cfg["sends_log_file"], {
        "sent_at": datetime.now().isoformat(),
        "warmup_day": warmup_day,
        "to_address": to_address,
        "subject": subject,
        "resend_id": resend_id,
        "status": status,
    })
    print(f"  -> {to_address} | {subject} | {status}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()

    cfg = load_config()
    resend.api_key = cfg["resend_api_key"]

    state = load_state(cfg["state_file"])
    day = warmup_day_number(state)
    volume = volume_for_day(cfg["ramp_schedule"], day)

    if args.status:
        bounce_rate, complaint_rate = recent_bounce_and_complaint_rate(
            cfg, cfg["lookback_days_for_rate_check"]
        )
        print(f"Warmup day: {day}")
        print(f"Today's target volume: {volume}")
        print(f"Bounce rate ({cfg['lookback_days_for_rate_check']}d): {bounce_rate:.2f}%")
        print(f"Complaint rate ({cfg['lookback_days_for_rate_check']}d): {complaint_rate:.2f}%")
        return

    if state.get("last_run_date") == date.today().isoformat():
        print("Already ran today. Exiting (avoid double-sending).")
        return

    bounce_rate, complaint_rate = recent_bounce_and_complaint_rate(
        cfg, cfg["lookback_days_for_rate_check"]
    )
    if bounce_rate > cfg["max_bounce_rate_pct"] or complaint_rate > cfg["max_complaint_rate_pct"]:
        print(
            f"SAFETY PAUSE: bounce rate {bounce_rate:.2f}% / complaint rate "
            f"{complaint_rate:.2f}% exceeds thresholds. Fix list quality / content "
            f"before resuming. No emails sent today."
        )
        return

    seeds = cfg["seed_accounts"]
    if not seeds:
        print("No seed_accounts configured in config.yaml. Add some and retry.")
        return

    targets = [random.choice(seeds) for _ in range(volume)] if volume > len(seeds) else \
        random.sample(seeds, volume)

    send_times = random_times_in_window(
        len(targets), cfg["send_window_start"], cfg["send_window_end"]
    )

    print(f"Warmup day {day}: sending {volume} emails across the window "
          f"{cfg['send_window_start']}-{cfg['send_window_end']}.")

    now = time.time()
    for addr, t in zip(targets, send_times):
        wait = max(0, t - now)
        if wait > 0 and not args.dry_run:
            time.sleep(min(wait, 3600))
        send_one(cfg, day, addr, dry_run=args.dry_run)
        now = time.time()

    if not args.dry_run:
        state["last_run_date"] = date.today().isoformat()
        save_state(cfg["state_file"], state)

    print("Done.")


if __name__ == "__main__":
    main()
