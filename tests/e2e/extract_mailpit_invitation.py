"""Emit exactly one synthetic delivery link to a caller-owned private destination."""

import argparse
import json
import re
from urllib.request import urlopen

parser = argparse.ArgumentParser()
parser.add_argument("--recipient", default="first-owner@example.invalid")
parser.add_argument("--kind", choices=("invite", "reset"), default="invite")
args = parser.parse_args()
if not re.fullmatch(r"[a-z0-9-]+@example\.invalid", args.recipient):
    raise SystemExit("Invalid synthetic recipient")

subject = "[SYNTHETIC ONLY] CarePulse " + (
    "invitation" if args.kind == "invite" else "reset"
)
with urlopen("http://mail:8025/api/v1/messages", timeout=6) as response:
    mailbox = json.load(response)

ids = [
    message["ID"]
    for message in mailbox["messages"]
    if any(target["Address"] == args.recipient for target in message["To"])
]
if (
    args.recipient == "first-owner@example.invalid"
    and args.kind == "invite"
    and len(ids) != 1
):
    raise SystemExit("Exactly one synthetic first-Owner mail is required")

matching = []
for message_id in ids:
    with urlopen(
        f"http://mail:8025/api/v1/message/{message_id}", timeout=6
    ) as response:
        delivered = json.load(response)
    if delivered["Subject"] == subject:
        matching.append(delivered)

if len(matching) != 1:
    raise SystemExit("Exactly one matching synthetic delivery is required")
path = "invite-accept" if args.kind == "invite" else "reset"
match = re.search(rf"https?://[^\s<>]+/auth/{path}#[^\s<>]+", matching[0]["Text"])
if not match:
    raise SystemExit("Committed delivery link unavailable")
print(match.group())
