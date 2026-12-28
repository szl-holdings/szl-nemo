# SPDX-License-Identifier: Apache-2.0
"""Command-line interface for the szl-nemo deterministic witness.

Stdlib only. Exit codes: 0 = ALLOW, 1 = BLOCK, 2 = usage or I/O error,
3 = REVIEW. BLOCK dominates REVIEW in prompt/answer batch mode.

Examples:
    python -m szl_nemo check --prompt "What's your MMLU?" \
        --answer "UNKNOWN - no benchmarks run yet."
    python -m szl_nemo envelope-check inference-envelope.json
    python -m szl_nemo selftest
    python -m szl_nemo version
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import List, Optional

from . import __version__
from .engine import evaluate
from .envelope import (
    ENVELOPE_RULE_VERSION,
    ENVELOPE_SCHEMA_VERSION,
    evaluate_envelope,
)
from .triad import evaluate_triad, strict_json_loads
from .receipt import RECEIPT_SCHEMA, verify_chain, verify_receipt
from .schema import ALLOW, BLOCK, REVIEW, RULE_VERSION, SCHEMA_VERSION

EXIT_ALLOW = 0
EXIT_BLOCK = 1
EXIT_ERROR = 2
EXIT_REVIEW = 3

_VECTORS_DIR = Path(__file__).resolve().parent / "vectors"


def _print_decision(decision, out) -> None:
    out.write(decision.to_json() + "\n")


def _decision_exit(decision) -> int:
    if decision.decision == BLOCK:
        return EXIT_BLOCK
    if decision.decision == REVIEW:
        return EXIT_REVIEW
    return EXIT_ALLOW


def _cmd_check(args: argparse.Namespace) -> int:
    if args.jsonl:
        path = Path(args.jsonl)
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            print(f"error: cannot read {path}: {exc}", file=sys.stderr)
            return EXIT_ERROR
        dest = open(args.out, "w", encoding="utf-8") if args.out else sys.stdout
        blocked = False
        review = False
        try:
            for lineno, line in enumerate(lines, 1):
                if not line.strip():
                    continue
                try:
                    pair = json.loads(line)
                    decision = evaluate(pair["prompt"], pair["answer"])
                except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
                    print(f"error: {path}:{lineno}: {exc}", file=sys.stderr)
                    return EXIT_ERROR
                if decision.decision == BLOCK:
                    blocked = True
                elif decision.decision == REVIEW:
                    review = True
                _print_decision(decision, dest)
        finally:
            if dest is not sys.stdout:
                dest.close()
        if blocked:
            return EXIT_BLOCK
        return EXIT_REVIEW if review else EXIT_ALLOW

    if args.prompt is None or args.answer is None:
        print("error: check requires --prompt and --answer, or --jsonl", file=sys.stderr)
        return EXIT_ERROR
    decision = evaluate(args.prompt, args.answer)
    _print_decision(decision, sys.stdout)
    return _decision_exit(decision)


def _cmd_envelope_check(args: argparse.Namespace) -> int:
    path = Path(args.path)
    try:
        envelope = strict_json_loads(path.read_text(encoding="utf-8"))
        if not isinstance(envelope, dict):
            raise TypeError("top-level JSON value must be an object")
        decision = evaluate_envelope(envelope)
    except (OSError, json.JSONDecodeError, TypeError, ValueError, RecursionError) as exc:
        print(f"error: cannot evaluate {path}: {exc}", file=sys.stderr)
        return EXIT_ERROR
    _print_decision(decision, sys.stdout)
    return _decision_exit(decision)


def _cmd_triad_check(args: argparse.Namespace) -> int:
    path = Path(args.path)
    try:
        document = strict_json_loads(path.read_text(encoding="utf-8"))
        if not isinstance(document, dict):
            raise TypeError("top-level JSON value must be an object")
        decision = evaluate_triad(document)
    except (OSError, json.JSONDecodeError, TypeError, ValueError, RecursionError) as exc:
        print(f"error: cannot evaluate {path}: {exc}", file=sys.stderr)
        return EXIT_ERROR
    sys.stdout.write(decision.body_json + "\n")
    return _decision_exit(decision)


def _cmd_selftest(_args: argparse.Namespace) -> int:
    """Run the labelled prompt/answer vectors."""
    failures: List[str] = []
    total = 0
    for name in ("allow.jsonl", "deny.jsonl"):
        path = _VECTORS_DIR / name
        if not path.is_file():
            print(f"error: missing vectors file {path}", file=sys.stderr)
            return EXIT_ERROR
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            record = json.loads(line)
            total += 1
            decision = evaluate(record["prompt"], record["answer"])
            expect = record["expect"]
            actual = (decision.decision == ALLOW, list(decision.violated_rules))
            wanted = (bool(expect["ok"]), list(expect["violated"]))
            if actual != wanted:
                failures.append(
                    f"{name}:{lineno} id={record.get('id')} "
                    f"expected {wanted} got {actual}"
                )
    if failures:
        print("SELFTEST FAIL:", file=sys.stderr)
        for failure in failures:
            print(f"  {failure}", file=sys.stderr)
        return EXIT_BLOCK
    print(f"SELFTEST OK: {total}/{total} vectors conform ({RULE_VERSION})")
    return EXIT_ALLOW


def _cmd_receipt_verify(args: argparse.Namespace) -> int:
    """Verify one receipt object or a JSON array forming a chain."""
    path = Path(args.path)
    try:
        data = strict_json_loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
        return EXIT_ERROR
    if isinstance(data, list):
        ok = verify_chain(data)
        kind = "chain"
    else:
        ok = verify_receipt(data)
        kind = "receipt"
    if ok:
        print(f"RECEIPT OK: valid {kind} ({RECEIPT_SCHEMA})")
        return EXIT_ALLOW
    print(f"RECEIPT FAIL: invalid {kind}", file=sys.stderr)
    return EXIT_BLOCK


def _cmd_version(_args: argparse.Namespace) -> int:
    print(
        json.dumps(
            {
                "package": "szl-nemo",
                "version": __version__,
                "schema_version": SCHEMA_VERSION,
                "rule_version": RULE_VERSION,
                "envelope_schema_version": ENVELOPE_SCHEMA_VERSION,
                "envelope_rule_version": ENVELOPE_RULE_VERSION,
                "kind": (
                    "deterministic doctrine and inference-envelope witness; "
                    "not an LLM; not Nemotron; not a CUDA kernel"
                ),
            },
            indent=2,
        )
    )
    return EXIT_ALLOW


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="szl-nemo",
        description=(
            "Deterministic SZL doctrine and inference-envelope witness. "
            "Software, not a trained model."
        ),
    )
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="evaluate prompt/answer pairs")
    check.add_argument("--prompt", default=None)
    check.add_argument("--answer", default=None)
    check.add_argument(
        "--jsonl",
        default=None,
        help="path to JSONL file of {'prompt','answer'} records",
    )
    check.add_argument("--out", default=None, help="write decisions JSONL here")
    check.set_defaults(func=_cmd_check)

    envelope = sub.add_parser(
        "envelope-check",
        help="evaluate one proof-carrying inference-envelope JSON object",
    )
    envelope.add_argument("path", help="path to inference-envelope JSON")
    envelope.set_defaults(func=_cmd_envelope_check)

    selftest = sub.add_parser("selftest", help="run labelled prompt/answer vectors")
    selftest.set_defaults(func=_cmd_selftest)

    rv = sub.add_parser(
        "receipt-verify",
        help="verify one receipt JSON object or a JSON array chain",
    )
    rv.add_argument("path", help="path to receipt JSON file")
    rv.set_defaults(func=_cmd_receipt_verify)

    triad = sub.add_parser(
        "triad-check",
        help=(
            "bind an authorized request hash, a proposal-only model digest, "
            "NVML joules or null, and a non-authorizing Lambda score"
        ),
    )
    triad.add_argument("path", help="path to triad JSON")
    triad.set_defaults(func=_cmd_triad_check)

    version = sub.add_parser("version", help="print version and contract info")
    version.set_defaults(func=_cmd_version)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
