#!/usr/bin/env python3
"""Expected-value table for scripts/triage_pdf.py.

    uv run --with reportlab python3 tests/test_triage.py      # 0 = all match

Builds the fixtures with tests/make_fixtures.py into a temp dir, triages each,
and compares (columns, table-like region?, kind). Japanese cases are skipped if
make_fixtures.py found no Japanese font.

Covers the two misreads seen on 2026-12-26: a Japanese two-column page reported
as "too little text to judge" (no spaces -> one pdftotext word per column line),
and a ruled numeric table reported as a 5-column layout.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIAGE = HERE.parent / "scripts" / "triage_pdf.py"

# name: (columns, has table bands, kind)
CASES = {
    "en_1col": (1, False, "text"),
    "en_2col": (2, False, "multi-column"),
    "en_table": (1, True, "text"),
    "ja_1col": (1, False, "text"),
    "ja_2col": (2, False, "multi-column"),
    "ja_2col_narrow": (2, False, "multi-column"),
    "ja_table": (1, True, "text"),
}


def main():
    fails = 0
    with tempfile.TemporaryDirectory() as d:
        subprocess.run([sys.executable, str(HERE / "make_fixtures.py"), d], check=True)
        for name, want in CASES.items():
            pdf = Path(d) / f"{name}.pdf"
            if not pdf.exists():
                print(f"SKIP {name} (fixture not built)")
                continue
            out = json.loads(subprocess.run([sys.executable, str(TRIAGE), "--json", str(pdf)],
                                            capture_output=True, text=True, check=True).stdout)
            p = out["pages"][0]
            got = (p["columns"], bool(p["table_bands"]), p["kind"])
            ok = got == want
            fails += not ok
            print(f"{'OK  ' if ok else 'FAIL'} {name:16} got={got} want={want}")
    print("result:", "OK" if not fails else f"NG ({fails})")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
