#!/usr/bin/env python3
"""Verify the digital signatures in a PDF (e-Aadhaar or any CCA India-signed PDF)
using the same validation path as the viewer."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent / "app"
if str(APP_DIR) not in sys.path:
    sys.path.insert(0, str(APP_DIR))

from verify import validate_uploaded_bytes  # noqa: E402


REVOCATION_TEXT = {
    "embedded": "signer certificate checked using data embedded in the PDF",
    "embedded-unusable": "embedded data could not be used",
    "revoked": "revoked, according to data embedded in the PDF",
    "not-checked": "not checked (offline)",
}


def summary_lines(index: int, report: dict) -> list[str]:
    """Short per-signature summary printed after pyHanko's details."""
    lines = [f"Signature {index}: {'VALID' if report.get('valid') else 'INVALID'}"]
    if report.get("timeSource") == "timestamp":
        lines.append(f"  Checked as of: {report.get('checkedAsOf')} (timestamp from {report.get('timestampAuthority')})")
    if report.get("failureReason"):
        lines.append(f"  Reason: {report['failureReason']}")
    if report.get("hint"):
        lines.append(f"  Hint: {report['hint']}")
    lines.append(f"  Revocation: {REVOCATION_TEXT.get(report.get('revocation'), 'not checked (offline)')}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify the digital signatures in a PDF")
    parser.add_argument("pdf", type=Path, help="Path to the signed PDF")
    parser.add_argument(
        "-p",
        "--password",
        help="PDF password, if it has one (for e-Aadhaar: first 4 letters of the name in CAPS + birth year, e.g. NAME1990)",
    )
    args = parser.parse_args(argv)

    if not args.pdf.exists():
        print(f"Error: File not found: {args.pdf}", file=sys.stderr)
        return 1

    try:
        result = validate_uploaded_bytes(args.pdf.read_bytes(), args.password)
    except (ValueError, FileNotFoundError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    print(result["details"])
    print()
    for i, report in enumerate(result["reports"], 1):
        for line in summary_lines(i, report):
            print(line)
    print()
    print(f"Bottom line: {'VALID' if result['valid'] else 'INVALID'}")
    return 0 if result["valid"] else 1


if __name__ == "__main__":
    sys.exit(main())
