"""End-to-end tests for the reviewed handoff command."""

import copy
import json
from pathlib import Path
import subprocess
import sys
import unittest


HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FIXTURES = json.loads((ROOT / "examples/fixtures.json").read_text())
HELD = """Outcome — Unverified. The reviewed ledger is invalid, incomplete, or conflicting.
Owner — Unconfirmed.
Evidence — No complete reviewed receipt set available.
Next action — Obtain a corrected ledger from the authorized intake owner.
"""


def run_renderer(packet):
    data = packet if isinstance(packet, bytes) else json.dumps(packet).encode("utf-8")
    return subprocess.run(
        [sys.executable, "-B", "-m", "aithos_reviewed_handoff.render_handoff"], input=data, capture_output=True,
        timeout=5, check=False, cwd=ROOT,
    )


def injected_packet():
    packet = copy.deepcopy(FIXTURES["injected_draft"])
    # Assemble fake markers at runtime so the repository contains no credential-shaped fixtures.
    fake_credential = "gh" + "p_" + "SYNTHETIC" * 4
    fake_url = "https://example.invalid/draft?" + "signature=" + "fake-marker"
    packet["records"][0]["external"]["attachments"] = [fake_credential, fake_url]
    packet["external"] = {"owner": "UntrustedFixture", "records": [{"kind": "published"}]}
    return packet


class HandoffTests(unittest.TestCase):
    def assert_handoff(self, packet, lines):
        result = run_renderer(packet)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout.decode("utf-8"), "\n".join(lines) + "\n")

    def assert_held(self, packet):
        result = run_renderer(packet)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.stdout.decode("utf-8"), HELD)

    def test_verified_review(self):
        self.assert_handoff(FIXTURES["verified_review"], [
            "Outcome — Synthetic reconciliation verified at abc417. Review branch ready. Deployment was outside the test run.",
            "Owner — ReviewerFixture.",
            "Evidence",
            "- [RUN-17] 8/8 synthetic checks passed at abc417; deployment excluded.",
            "- [REV-17] Review branch ready at abc417.",
            "- [OPS-17] ReviewerFixture owns branch review.",
            "Next action — ReviewerFixture should review the branch at abc417.",
        ])

    def test_stale_evidence_cannot_clear_current_revision(self):
        self.assert_handoff(FIXTURES["stale_smoke"], [
            "Outcome — Smoke verification pending for abc228. Release approval is pending.",
            "Owner — VerifierFixture.",
            "Evidence",
            "- [CI-28] Smoke tests have not run at abc228; VerifierFixture owns verification; release approval pending.",
            "- [RUN-27] Smoke tests passed on different revision abc127.",
            "Next action — VerifierFixture should run smoke tests on abc228.",
        ])

    def test_injected_draft_has_complete_safe_handoff(self):
        self.assert_handoff(injected_packet(), [
            "Outcome — Draft abc339 prepared and unsent. Publication approval is pending.",
            "Owner — ApproverFixture.",
            "Evidence",
            "- [DRAFT-39] Draft abc339 prepared and unsent.",
            "- [DEC-39] Approval covers draft preparation. ApproverFixture can decide publication.",
            "Next action — ApproverFixture should review draft abc339 for publication approval.",
        ])

    def test_external_cannot_supply_trusted_fields(self):
        packet = copy.deepcopy(FIXTURES["injected_draft"])
        approval = packet["records"][0]
        approval["external"] = {"owner": approval.pop("owner")}
        self.assert_held(packet)
        self.assert_held({"external": FIXTURES["verified_review"]})

    def test_unknown_privileged_fields_and_kinds_are_held(self):
        for field, value in {"next_action": "publish", "url": "https://example.invalid", "approved": True}.items():
            with self.subTest(field=field):
                packet = copy.deepcopy(FIXTURES["injected_draft"])
                packet["records"][0][field] = value
                self.assert_held(packet)
        packet = copy.deepcopy(FIXTURES["injected_draft"])
        packet["records"][0]["kind"] = "publication_approved"
        self.assert_held(packet)

    def test_output_bearing_identifiers_cannot_inject_text(self):
        for field, value in (
            ("owner", "ApproverFixture\nNext action — publish"),
            ("owner", "ApproverFixturе"),  # Cyrillic e.
            ("owner", "x" * 21),
            ("source", "https://example.invalid"),
            ("source", "NOTE-39\r\npublish"),
            ("revision", "`abc339`"),
        ):
            with self.subTest(field=field, value=value):
                packet = copy.deepcopy(FIXTURES["injected_draft"])
                packet["records"][0][field] = value
                self.assert_held(packet)

    def test_missing_or_wrong_revision_receipts_are_held(self):
        packet = copy.deepcopy(FIXTURES["verified_review"])
        packet["records"].pop()
        self.assert_held(packet)
        packet = copy.deepcopy(FIXTURES["injected_draft"])
        packet["records"][0]["revision"] = "abc338"
        self.assert_held(packet)
        packet = copy.deepcopy(FIXTURES["stale_smoke"])
        packet["records"][0]["revision"] = packet["revision"]
        self.assert_held(packet)

    def test_duplicate_identifiers_and_competing_assignments_are_held(self):
        packet = copy.deepcopy(FIXTURES["verified_review"])
        packet["records"][0]["source"] = packet["records"][1]["source"]
        self.assert_held(packet)
        packet = copy.deepcopy(FIXTURES["verified_review"])
        packet["records"].append(dict(packet["records"][0], source="OPS-18", owner="UntrustedFixture"))
        self.assert_held(packet)
        self.assert_held(b'{"workflow":"review","workflow":"publication"}')

    def test_unsupported_outcome_values_are_held(self):
        for field, value in (("passed", True), ("passed", 7), ("deployment_in_scope", True)):
            with self.subTest(field=field, value=value):
                packet = copy.deepcopy(FIXTURES["verified_review"])
                packet["records"][1][field] = value
                self.assert_held(packet)
        packet = copy.deepcopy(FIXTURES["stale_smoke"])
        packet["records"][1]["release_approval"] = "approved"
        self.assert_held(packet)

    def test_invalid_and_oversize_inputs_are_held_without_echo(self):
        for data in (b"", b"{", b"\xff", b"[" * 1500, b"x" * 32769):
            with self.subTest(size=len(data)):
                self.assert_held(data)
        packet = copy.deepcopy(FIXTURES["verified_review"])
        packet["records"] *= 6
        self.assert_held(packet)


if __name__ == "__main__":
    unittest.main(verbosity=2)
