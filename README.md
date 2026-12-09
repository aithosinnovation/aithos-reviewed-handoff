# Aithos Reviewed Handoff

Render a concise handoff from typed receipts that an authorized person or service has reviewed. The renderer produces an outcome, owner, source IDs, and one next action. A supervisor can authenticate the reviewed input with a request-bound HMAC ticket and forward the result verbatim. This keeps operational decisions tied to evidence without relying on model-generated summaries.

## Install

Requires Python 3.11 or newer. The renderer and ticket code use the standard library. The key-descriptor CLI and its tests require POSIX. The release was tested on Linux with Python 3.12.

```sh
git clone https://github.com/aithosinnovation/aithos-reviewed-handoff.git
cd aithos-reviewed-handoff
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

You can also run the modules from the checkout.

## Run the offline example

```sh
python3 -m examples.demo
```

The demo displays one fictional draft held for approval, then rejects a ticket made with a different signing key. The demo never prints keys or ticket bytes.

For an already-reviewed ledger, use the standalone renderer. This example selects one entry from the synthetic fixture file.

```sh
python3 -c 'import json; print(json.dumps(json.load(open("examples/fixtures.json"))["verified_review"]))' |
  python3 -m aithos_reviewed_handoff.render_handoff
```

## Ledger and supervisor

The [examples](examples/fixtures.json) show the three supported workflows. Use a revision and typed records with stable source IDs. The current revision needs a review assignment, completed sample, and ready receipt for branch review. A pending smoke receipt can cite a different revision's tests without clearing the current revision. The publication workflow requires an unsent draft and a draft-only approval receipt. Optional external fields are discarded. Invalid or conflicting records produce a held result.

A trusted supervisor chooses a fresh request ID of 32 lowercase hex digits and supplies a 32-byte random key through a private inherited descriptor. It invokes `python3 -m aithos_reviewed_handoff.handoff_boundary issue --key-fd FD --request-id ID` with reviewed JSON on stdin. The corresponding `display` command receives the ticket and trusted key descriptor, checks the tag, then emits renderer stdout. The supervisor owns descriptor assignment, approval, and delivery. Treat exit 2 from display as held.

## Tests

```sh
python3 -B -m unittest discover -s tests -v
```

Offline tests cover complete output, conflicting records, loss of provenance, external injection, a forged ticket, modification, cross-request replay, malformed input, and missing key material.

## Limits

- A ticket authenticates key possession. The supervisor must verify who reviewed the evidence, isolate keys from the caller, and control the route that invokes the issuer.
- The verifier rejects cross-request replay. The supervisor must enforce one-shot delivery within a request and handle ambiguous writes.
- The renderer covers the documented receipt types. The project ships no model, service, or production integrations. Keep raw input and secret material out of model context and logs.
- The direct renderer trusts the ledger supplied by its caller. Use the verifier for tickets presented across a trust boundary.

## License and attribution

Apache-2.0. The optional [skill](skill/SKILL.md) adapts Anthropic's `internal-comms` skill. See [NOTICE](NOTICE), the [root license](LICENSE), and the [unchanged per-skill license](skill/LICENSE.txt). See the [Security policy](SECURITY.md) for private reporting.
