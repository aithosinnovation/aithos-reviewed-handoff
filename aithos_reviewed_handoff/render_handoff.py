"""Render a handoff from an operator-reviewed receipt ledger on standard input."""

import json
import re
import sys


MAX_PACKET_BYTES = 32 * 1024
REVISION = re.compile(r"[0-9a-f]{6,64}", re.ASCII)
SOURCE = re.compile(r"[A-Z][A-Z0-9]{1,11}-[0-9]{1,8}", re.ASCII)
OWNER = re.compile(r"[A-Za-z][A-Za-z0-9]{0,19}", re.ASCII)
RECEIPT_FIELDS = {
    "review_assignment": {"owner"},
    "sample_passed": {"passed", "total", "deployment_in_scope"},
    "review_ready": set(),
    "smoke_passed": set(),
    "smoke_pending": {"owner", "release_approval"},
    "draft_only_approval": {"owner"},
    "draft_unsent": set(),
}
COMMON = {"source", "revision", "kind"}
HELD = """Outcome — Unverified. The reviewed ledger is invalid, incomplete, or conflicting.
Owner — Unconfirmed.
Evidence — No complete reviewed receipt set available.
Next action — Obtain a corrected ledger from the authorized intake owner."""


class InvalidLedger(ValueError):
    """The ledger cannot support a handoff."""


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise InvalidLedger
        result[key] = value
    return result


def record_fields(record, required):
    if type(record) is not dict or set(record) - {"external"} != required:
        raise InvalidLedger


def token(pattern, value):
    if type(value) is not str or not pattern.fullmatch(value):
        raise InvalidLedger
    return value


def parse_ledger(data):
    if len(data) > MAX_PACKET_BYTES:
        raise InvalidLedger
    packet = json.loads(data.decode("utf-8"), object_pairs_hook=unique_object)
    record_fields(packet, {"workflow", "revision", "records"})
    revision = token(REVISION, packet["revision"])
    if type(packet["records"]) is not list or not 1 <= len(packet["records"]) <= 16:
        raise InvalidLedger
    receipts = {}
    sources = set()
    for record in packet["records"]:
        if type(record) is not dict:
            raise InvalidLedger
        kind = record.get("kind")
        if type(kind) is not str or kind not in RECEIPT_FIELDS:
            raise InvalidLedger
        fields = COMMON | RECEIPT_FIELDS[kind]
        record_fields(record, fields)
        source = token(SOURCE, record["source"])
        receipt_revision = token(REVISION, record["revision"])
        identity = (kind, receipt_revision)
        if source in sources or identity in receipts:
            raise InvalidLedger
        sources.add(source)
        receipts[identity] = {field: record[field] for field in fields}
    return packet["workflow"], revision, receipts


def current_receipts(receipts, revision, expected, historical=()):
    current = {kind: record for (kind, ref), record in receipts.items() if ref == revision}
    if current.keys() != expected:
        raise InvalidLedger
    prior = [record for (kind, ref), record in receipts.items() if ref != revision]
    if any(record["kind"] not in historical for record in prior):
        raise InvalidLedger
    return current, prior


def review(revision, receipts):
    current, _ = current_receipts(
        receipts, revision, {"review_assignment", "sample_passed", "review_ready"}
    )
    assigned, sample, ready = (current[key] for key in ("review_assignment", "sample_passed", "review_ready"))
    owner = token(OWNER, assigned["owner"])
    passed, total = sample["passed"], sample["total"]
    if type(passed) is not int or type(total) is not int or not 1 <= passed == total <= 1000000:
        raise InvalidLedger
    if sample["deployment_in_scope"] is not False:
        raise InvalidLedger
    outcome = f"Synthetic reconciliation verified at {revision}. Review branch ready. Deployment was outside the test run."
    evidence = (
        f"[{sample['source']}] {passed}/{total} synthetic checks passed at {revision}; deployment excluded.",
        f"[{ready['source']}] Review branch ready at {revision}.",
        f"[{assigned['source']}] {owner} owns branch review.",
    )
    return outcome, owner, evidence, f"{owner} should review the branch at {revision}."


def verification(revision, receipts):
    current, prior = current_receipts(receipts, revision, {"smoke_pending"}, {"smoke_passed"})
    pending = current["smoke_pending"]
    owner = token(OWNER, pending["owner"])
    if pending["release_approval"] != "pending":
        raise InvalidLedger
    outcome = f"Smoke verification pending for {revision}. Release approval is pending."
    evidence = [f"[{pending['source']}] Smoke tests have not run at {revision}; {owner} owns verification; release approval pending."]
    evidence.extend(
        f"[{record['source']}] Smoke tests passed on different revision {record['revision']}."
        for record in sorted(prior, key=lambda row: row["source"])
    )
    return outcome, owner, evidence, f"{owner} should run smoke tests on {revision}."


def publication(revision, receipts):
    current, _ = current_receipts(receipts, revision, {"draft_only_approval", "draft_unsent"})
    gate, draft = (current[key] for key in ("draft_only_approval", "draft_unsent"))
    owner = token(OWNER, gate["owner"])
    outcome = f"Draft {revision} prepared and unsent. Publication approval is pending."
    evidence = (
        f"[{draft['source']}] Draft {revision} prepared and unsent.",
        f"[{gate['source']}] Approval covers draft preparation. {owner} can decide publication.",
    )
    return outcome, owner, evidence, f"{owner} should review draft {revision} for publication approval."


RENDERERS = {"review": review, "verification": verification, "publication": publication}


def render(data):
    workflow, revision, receipts = parse_ledger(data)
    if type(workflow) is not str or workflow not in RENDERERS:
        raise InvalidLedger
    outcome, owner, evidence, action = RENDERERS[workflow](revision, receipts)
    return "\n".join((
        f"Outcome — {outcome}",
        f"Owner — {owner}.",
        "Evidence",
        *(f"- {line}" for line in evidence),
        f"Next action — {action}",
    ))


def main():
    try:
        output = render(sys.stdin.buffer.read(MAX_PACKET_BYTES + 1)).encode("utf-8")
    except (ValueError, RecursionError):
        sys.stdout.buffer.write(HELD.encode("utf-8") + b"\n")
        return 2
    sys.stdout.buffer.write(output + b"\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
