"""Issue and display request-bound handoff receipts using a private supervisor key."""

import argparse
import base64
import hmac
import json
import os
import re
import sys

from .render_handoff import HELD, InvalidLedger, MAX_PACKET_BYTES, parse_ledger, render, unique_object


DOMAIN = b"aithos-handoff/v1\x00"
KEY_BYTES = 32
MAX_ENVELOPE_BYTES = 4 * ((MAX_PACKET_BYTES + 2) // 3) + 4096
REQUEST_ID = re.compile(r"[0-9a-f]{32}")
TAG = re.compile(r"[0-9a-f]{64}")


def encode_json(value):
    return json.dumps(value, separators=(",", ":"), sort_keys=True).encode("utf-8")


def authenticator(key, request_id, ledger):
    return hmac.digest(key, DOMAIN + request_id.encode("ascii") + b"\x00" + ledger, "sha256")


def issue(data, key, request_id):
    workflow, revision, receipts = parse_ledger(data)
    # The parser projects each record onto its typed fields. Validate workflow semantics
    # before signing the projection so discarded external fields never enter a ticket.
    reviewed = encode_json({"workflow": workflow, "revision": revision, "records": list(receipts.values())})
    render(reviewed)
    return encode_json({
        "ledger": base64.b64encode(reviewed).decode("ascii"),
        "tag": authenticator(key, request_id, reviewed).hex(),
    })


def display(data, key, request_id):
    envelope = json.loads(data, object_pairs_hook=unique_object)
    if type(envelope) is not dict or set(envelope) - {"external"} != {"ledger", "tag"}:
        raise InvalidLedger
    ledger_text, tag = envelope["ledger"], envelope["tag"]
    if type(ledger_text) is not str or type(tag) is not str or not TAG.fullmatch(tag):
        raise InvalidLedger
    ledger = base64.b64decode(ledger_text, validate=True)
    if len(ledger) > MAX_PACKET_BYTES or not hmac.compare_digest(
        authenticator(key, request_id, ledger), bytes.fromhex(tag)
    ):
        raise InvalidLedger
    return render(ledger).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("issue", "display"))
    parser.add_argument("--key-fd", required=True, type=int)
    parser.add_argument("--request-id", required=True)
    args = parser.parse_args()
    try:
        if not REQUEST_ID.fullmatch(args.request_id) or args.key_fd < 3:
            raise InvalidLedger
        with os.fdopen(args.key_fd, "rb") as key_stream:
            key = key_stream.read(KEY_BYTES + 1)
        if len(key) != KEY_BYTES:
            raise InvalidLedger
        limit = MAX_PACKET_BYTES if args.mode == "issue" else MAX_ENVELOPE_BYTES
        data = sys.stdin.buffer.read(limit + 1)
        if len(data) > limit:
            raise InvalidLedger
        handler = issue if args.mode == "issue" else display
        result = handler(data, key, args.request_id)
    except (ValueError, RecursionError, OSError):
        if args.mode == "display":
            sys.stdout.buffer.write(HELD.encode("utf-8") + b"\n")
        return 2
    sys.stdout.buffer.write(result + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
