"""
Small FastAPI receiver for Resend webhooks — flat-file logging, no database.

Point your Resend webhook endpoint (Dashboard -> Webhooks) at:
    https://yourserver.com/webhook/resend

Subscribe to at least: email.bounced, email.complained, email.delivered, email.opened

Each event is appended as one JSON line to events_log_file (config.yaml).
warmup.py reads this file directly for its bounce/complaint safety check.

Run with: uvicorn webhook_listener:app --host 0.0.0.0 --port 8000
"""
import json
from datetime import datetime

import yaml
from fastapi import FastAPI, Request

with open("config.yaml") as f:
    CFG = yaml.safe_load(f)

app = FastAPI()


def append_jsonl(path, record: dict):
    with open(path, "a") as f:
        f.write(json.dumps(record) + "\n")


@app.post("/webhook/resend")
async def resend_webhook(request: Request):
    payload = await request.json()
    event_type = payload.get("type", "unknown")
    resend_id = payload.get("data", {}).get("email_id")

    append_jsonl(CFG["events_log_file"], {
        "received_at": datetime.now().isoformat(),
        "resend_id": resend_id,
        "event_type": event_type,
        "raw": payload,
    })
    return {"ok": True}


# NOTE: for production, verify the Svix signature headers Resend sends
# (svix-id, svix-timestamp, svix-signature) against your webhook secret
# before trusting the payload. See Resend's webhook docs for the exact
# verification snippet — don't skip this on a public endpoint.
