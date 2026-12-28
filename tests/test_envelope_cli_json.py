# SPDX-License-Identifier: Apache-2.0
"""The envelope CLI rejects ambiguous or non-standard JSON before evaluation."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_envelope import _envelope


ROOT = Path(__file__).resolve().parents[1]


class EnvelopeCliJsonTests(unittest.TestCase):
    def run_document(
        self, text: str, command: str = "envelope-check"
    ) -> subprocess.CompletedProcess:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "envelope.json"
            path.write_text(text, encoding="utf-8")
            return subprocess.run(
                [sys.executable, "-m", "szl_nemo", command, str(path)],
                cwd=ROOT,
                env=dict(os.environ, PYTHONPATH=str(ROOT)),
                capture_output=True,
                text=True,
            )

    def assert_invalid_json(
        self, text: str, reason: str, command: str = "envelope-check"
    ) -> None:
        result = self.run_document(text, command)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertIn(reason, result.stderr)
        self.assertNotIn("Traceback", result.stderr)

    def test_duplicate_top_level_key_is_rejected(self) -> None:
        text = json.dumps(_envelope())
        text = text.replace(
            '"stage": "POST_GENERATION"',
            '"stage": "PRE_GENERATION", "stage": "POST_GENERATION"',
        )
        self.assert_invalid_json(text, "duplicate key stage")

    def test_duplicate_nested_key_is_rejected(self) -> None:
        text = json.dumps(_envelope()).replace(
            '"executed": false', '"executed": true, "executed": false'
        )
        self.assert_invalid_json(text, "duplicate key executed")

    def test_nonfinite_json_numbers_are_rejected(self) -> None:
        for token in ("NaN", "Infinity", "-Infinity", "1e9999"):
            with self.subTest(token=token):
                text = json.dumps(_envelope())[:-1] + ', "extra": ' + token + '}'
                self.assert_invalid_json(text, "non-finite")

    def test_deep_envelope_json_is_input_error(self) -> None:
        text = '{"extra": ' + '[' * 2000 + '0' + ']' * 2000 + '}'
        self.assert_invalid_json(text, "recursion depth", "envelope-check")

    def test_deep_triad_json_is_input_error(self) -> None:
        text = '{"extra": ' + '[' * 2000 + '0' + ']' * 2000 + '}'
        self.assert_invalid_json(text, "recursion depth", "triad-check")

    def test_unambiguous_documents_retain_decision_exit_codes(self) -> None:
        blocked = _envelope()
        blocked["authority"]["executed"] = True
        cases = (
            (_envelope(), "ALLOW", 0),
            (blocked, "BLOCK", 1),
            (_envelope("PRE_TOOL"), "REVIEW", 3),
        )
        for document, decision, code in cases:
            with self.subTest(decision=decision):
                result = self.run_document(json.dumps(document))
                self.assertEqual(result.returncode, code, result.stderr)
                self.assertEqual(json.loads(result.stdout)["decision"], decision)
                self.assertEqual(result.stderr, "")
