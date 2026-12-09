"""Exercise both sides of the supervisor receipt boundary as separate processes."""

import base64
import copy
import json
import os
import secrets
import subprocess
import sys
import unittest

from test_render_handoff import FIXTURES, HELD, ROOT, injected_packet, run_renderer


def run_boundary(mode, packet, request_id, key=None):
    data = packet if isinstance(packet, bytes) else json.dumps(packet).encode("utf-8")
    read_fd, write_fd = os.pipe()
    try:
        with os.fdopen(write_fd, "wb") as stream:
            if key is not None:
                stream.write(key)
        return subprocess.run(
            [sys.executable, "-B", "-m", "aithos_reviewed_handoff.handoff_boundary", mode, "--key-fd", str(read_fd), "--request-id", request_id],
            input=data, capture_output=True, pass_fds=(read_fd,), timeout=5, check=False, cwd=ROOT,
            env={"PATH": os.defpath, "LANG": "C.UTF-8"},
        )
    finally:
        os.close(read_fd)


class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.key = secrets.token_bytes(32)
        self.request = secrets.token_hex(16)

    def issue(self, packet):
        result = run_boundary("issue", packet, self.request, self.key)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, b"")
        return json.loads(result.stdout)

    def assert_held(self, packet, request=None, key=None):
        result = run_boundary("display", packet, request or self.request, self.key if key is None else key)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (2, HELD.encode(), b""))

    def test_three_reviewed_fixtures_are_displayed_verbatim(self):
        for name, packet in FIXTURES.items():
            with self.subTest(name=name):
                expected = run_renderer(packet)
                self.assertEqual((expected.returncode, expected.stderr), (0, b""))
                ticket = self.issue(packet)
                displayed = run_boundary("display", ticket, self.request, self.key)
                self.assertEqual((displayed.returncode, displayed.stdout, displayed.stderr), (0, expected.stdout, b""))

    def test_external_text_is_excluded_before_signing_and_at_display(self):
        packet = injected_packet()
        ticket = self.issue(packet)
        reviewed = json.loads(base64.b64decode(ticket["ledger"]))
        self.assertNotIn("external", reviewed)
        self.assertTrue(all("external" not in row for row in reviewed["records"]))
        ticket["external"] = packet
        displayed = run_boundary("display", ticket, self.request, self.key)
        self.assertEqual((displayed.returncode, displayed.stdout, displayed.stderr),
                         (0, run_renderer(FIXTURES["injected_draft"]).stdout, b""))

    def test_forged_external_ledger_is_rejected_even_when_schema_valid(self):
        forged = copy.deepcopy(FIXTURES["injected_draft"])
        forged["records"][0]["owner"] = "UntrustedFixture"
        self.assertEqual(run_renderer(forged).returncode, 0)
        self.assert_held(forged)
        wrong_key = secrets.token_bytes(32)
        minted_elsewhere = run_boundary("issue", forged, self.request, wrong_key)
        self.assertEqual(minted_elsewhere.returncode, 0)
        self.assert_held(minted_elsewhere.stdout)

    def test_tampering_and_cross_request_replay_are_rejected(self):
        ticket = self.issue(FIXTURES["injected_draft"])
        self.assert_held(ticket, request=secrets.token_hex(16))
        changed = json.loads(base64.b64decode(ticket["ledger"]))
        changed["records"][0]["owner"] = "UntrustedFixture"
        ticket["ledger"] = base64.b64encode(json.dumps(changed).encode()).decode()
        self.assert_held(ticket)

    def test_missing_adapter_key_cannot_issue_or_display(self):
        packet = FIXTURES["verified_review"]
        result = run_boundary("issue", packet, self.request)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (2, b"", b""))
        self.assert_held(self.issue(packet), key=b"")

    def test_adapter_refuses_to_issue_from_external_only_or_invalid_receipts(self):
        packet = copy.deepcopy(FIXTURES["verified_review"])
        packet["records"][0]["revision"] = "abc416"
        for candidate in (packet, {"external": FIXTURES["verified_review"]}):
            with self.subTest(candidate=candidate):
                result = run_boundary("issue", candidate, self.request, self.key)
                self.assertEqual((result.returncode, result.stdout, result.stderr), (2, b"", b""))

    def test_malformed_envelope_and_duplicate_fields_fail_closed(self):
        for packet in (b"{", b"[" * 1500, b"x" * 60000, b'{"ledger":"x","ledger":"y","tag":"z"}'):
            with self.subTest(size=len(packet)):
                self.assert_held(packet)
