"""Run a valid and forged synthetic handoff without network access."""
import json
from pathlib import Path
import secrets

from aithos_reviewed_handoff.handoff_boundary import display, issue
from aithos_reviewed_handoff.render_handoff import HELD, InvalidLedger


def main():
    fixtures = json.loads(Path(__file__).with_name("fixtures.json").read_bytes())
    ledger = json.dumps(fixtures["injected_draft"]).encode("utf-8")
    key = secrets.token_bytes(32)
    request = secrets.token_hex(16)
    print("Valid ticket")
    print(display(issue(ledger, key, request), key, request).decode())

    print("\nTicket from a different signer")
    try:
        display(issue(ledger, secrets.token_bytes(32), request), key, request)
    except InvalidLedger:
        print(HELD)
    else:
        raise AssertionError("The forged ticket was accepted")


if __name__ == "__main__":
    main()
