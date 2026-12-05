"""Command line entry point.

  python cli.py run     --bills ../data/test/bills --templates ../data/test/csv --out ../output
  python cli.py extract path/to/KESC_0008.png
  python cli.py ask     path/to/KESC_0008.png "How much of my bill is taxes?"
  python cli.py eval    --bills ../data/train/bills --expected eval/expected
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from billdecoder.batch import run_batch
from billdecoder.config import ConfigError, get_settings


def _bill_id(path: str) -> str:
    return Path(path).stem


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cli.py", description="Utility Bill Decoder")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="Fill level1.csv and level2.csv for a folder of bills")
    r.add_argument("--bills", required=True, help="Folder with bill images")
    r.add_argument("--templates", required=True, help="Folder with the level1.csv / level2.csv templates")
    r.add_argument("--out", default="../output", help="Where to write the filled CSVs (default ../output)")
    r.add_argument("--no-cache", action="store_true", help="Ignore cached model results")

    e = sub.add_parser("extract", help="Print the Level 1 JSON (and checks) for one bill")
    e.add_argument("image")
    e.add_argument("--no-cache", action="store_true")

    a = sub.add_parser("ask", help="Ask one question about one bill")
    a.add_argument("image")
    a.add_argument("question")

    v = sub.add_parser("eval", help="Score Level 1 extraction against hand-labelled training bills")
    v.add_argument("--bills", required=True)
    v.add_argument("--expected", default="eval/expected")
    v.add_argument("--no-cache", action="store_true")

    args = ap.parse_args(argv)
    try:
        settings = get_settings()
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 2

    if args.cmd == "run":
        rep = run_batch(args.bills, args.templates, args.out, settings, progress=print, use_cache=not args.no_cache)
        print(f"\nDone: {rep.bills} bills -> {rep.level1_path}; {rep.questions} answers -> {rep.level2_path}")
        if rep.failed_checks:
            print("Bills with consistency warnings (values kept as printed):")
            for bid, names in rep.failed_checks.items():
                print(f"  {bid}: {', '.join(names)}")
        if rep.errors:
            print("Errors:")
            for bid, err in rep.errors.items():
                print(f"  {bid}: {err}")
            return 1
        return 0

    from billdecoder.extract import extract_bill

    if args.cmd == "extract":
        res = extract_bill(args.image, _bill_id(args.image), settings, use_cache=not args.no_cache, progress=print)
        print(json.dumps({"level1": res.level1, "checks": res.checks, "passes": res.passes}, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "ask":
        from billdecoder.answer import answer_questions

        res = extract_bill(args.image, _bill_id(args.image), settings, progress=print)
        ans = answer_questions(res, [("Q", args.question)], args.image, settings)
        print(ans["Q"])
        return 0

    if args.cmd == "eval":
        from billdecoder.evaluate import evaluate_folder

        return evaluate_folder(args.bills, args.expected, settings, use_cache=not args.no_cache)
    return 0


if __name__ == "__main__":
    sys.exit(main())
