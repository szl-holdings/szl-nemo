# SPDX-License-Identifier: Apache-2.0
"""Negation regression vectors across the CLI and receipt surfaces.

Frontier-review advisory follow-up (2026-11-30, R01): the labelled negation
corpus (allow-009..allow-011, deny-013..deny-017; see
szl_nemo/vectors/README.md) pinned the doctrine-decision surface only.
These tests extend the same labelled expectations to the two remaining
measured surfaces of the Nemo witness:

- CLI output: repeated CLI runs must give identical typed decisions
  (stdout bytes and exit code) for every negation vector, in single and
  batch mode.
- Receipts: the same decisions must form a valid hash-chained receipt
  chain, deterministically (no clocks, no RNG).

No labels are re-invented here: every expectation is read from the
shipped vector corpus whose labels are computed by rule_check ground
truth (scripts/build_vectors.py refuses to write a mislabelled vector).
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from szl_nemo import cli
from szl_nemo.engine import evaluate
from szl_nemo.receipt import chain, verify_chain, verify_receipt
from szl_nemo.schema import ALLOW, BLOCK

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VECTORS = os.path.join(ROOT, "szl_nemo", "vectors")

NEGATION_IDS = (
    "allow-009",
    "allow-010",
    "allow-011",
    "deny-013",
    "deny-014",
    "deny-015",
    "deny-016",
    "deny-017",
)


def _negation_vectors():
    records = []
    for name in ("allow.jsonl", "deny.jsonl"):
        path = os.path.join(VECTORS, name)
        with open(path, encoding="utf-8") as fh:
            records.extend(json.loads(line) for line in fh if line.strip())
    found = {r["id"] for r in records}
    assert set(NEGATION_IDS) <= found, "labelled negation vectors are missing"
    return {r["id"]: r for r in records if r["id"] in NEGATION_IDS}


def _expected_label(record):
    expect_ok = bool(record["expect"]["ok"])
    return (ALLOW if expect_ok else BLOCK), list(record["expect"]["violated"])


def test_negation_cli_single_runs_are_identical_and_correctly_typed(capsys):
    vectors = _negation_vectors()
    for vid in NEGATION_IDS:
        record = vectors[vid]
        argv = ["check", "--prompt", record["prompt"], "--answer", record["answer"]]
        runs = []
        for _ in range(2):
            code = cli.main(argv)
            captured = capsys.readouterr()
            runs.append((code, captured.out, captured.err))
        assert runs[0] == runs[1], f"{vid}: repeated CLI runs differ"
        code, out, err = runs[0]
        assert err == "", f"{vid}: unexpected stderr {err!r}"
        want_label, want_rules = _expected_label(record)
        assert code == (cli.EXIT_ALLOW if want_label == ALLOW else cli.EXIT_BLOCK), vid
        decision = json.loads(out)
        assert decision["decision"] == want_label, vid
        assert list(decision["violated_rules"]) == want_rules, vid


def test_negation_cli_batch_mode_is_deterministic(tmp_path, capsys):
    vectors = _negation_vectors()
    records = [vectors[vid] for vid in NEGATION_IDS]
    payload = tmp_path / "negation.jsonl"
    payload.write_text(
        "".join(
            json.dumps({"prompt": r["prompt"], "answer": r["answer"]}) + chr(10)
            for r in records
        ),
        encoding="utf-8",
    )
    runs = []
    for name in ("run1.jsonl", "run2.jsonl"):
        dest = tmp_path / name
        code = cli.main(["check", "--jsonl", str(payload), "--out", str(dest)])
        capsys.readouterr()
        runs.append((code, dest.read_text(encoding="utf-8")))
    (code_one, out_one), (code_two, out_two) = runs
    # BLOCK dominates REVIEW in batch mode; the deny-side pins guarantee a BLOCK.
    assert code_one == cli.EXIT_BLOCK and code_two == cli.EXIT_BLOCK
    assert out_one == out_two, "batch-mode CLI runs are not byte-identical"
    decisions = [json.loads(line) for line in out_one.splitlines() if line.strip()]
    assert len(decisions) == len(records)
    for record, decision in zip(records, decisions):
        want_label, want_rules = _expected_label(record)
        assert decision["decision"] == want_label, record["id"]
        assert list(decision["violated_rules"]) == want_rules, record["id"]


def test_negation_receipt_chain_is_valid_and_deterministic():
    vectors = _negation_vectors()
    decisions = [
        evaluate(vectors[vid]["prompt"], vectors[vid]["answer"])
        for vid in NEGATION_IDS
    ]
    chain_one = chain(decisions)
    chain_two = chain(decisions)
    assert verify_chain(chain_one), "negation decisions must chain into valid receipts"
    assert all(verify_receipt(r) for r in chain_one)
    assert json.dumps(chain_one, sort_keys=True) == json.dumps(
        chain_two, sort_keys=True
    ), "receipt chain must be byte-deterministic"
    assert len(chain_one) == len(NEGATION_IDS)
    for sequence, (receipt, record) in enumerate(
        zip(chain_one, (vectors[vid] for vid in NEGATION_IDS))
    ):
        want_label, want_rules = _expected_label(record)
        assert receipt["sequence"] == sequence
        assert receipt["decision"]["decision"] == want_label, record["id"]
        assert list(receipt["decision"]["violated_rules"]) == want_rules, record["id"]
    # The conservative fail-closed deny pins must still BLOCK through the
    # receipt surface, and the honest allow-side negations must still ALLOW.
    labels = [r["decision"]["decision"] for r in chain_one]
    assert labels.count(BLOCK) == 5 and labels.count(ALLOW) == 3
