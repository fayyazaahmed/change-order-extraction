"""Reliability check: do confidence scores mean something?

usage: python scripts/calibrate.py outputs/ labels/
labels/<stem>.json holds the true value per field (null = absent from the document).
Prints accuracy per confidence bucket, ECE, and how many wrong documents were flagged.
"""
import json, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from co_extract.normalize import FIELDS, norm_text, parse_date  # noqa: E402

BUCKETS = [(0, .5), (.5, .7), (.7, .85), (.85, 1.01)]


def match(field, pred, truth):
    if pred is None or truth is None:
        return pred is None and truth is None
    if field == "date":
        return parse_date(str(pred))[0] == parse_date(str(truth))[0]
    if field == "amount":
        return abs(float(pred) - float(truth)) < 0.01
    if field in ("description", "requested_by", "project_name"):
        a, b = set(norm_text(pred).split()), set(norm_text(truth).split())
        return bool(a | b) and len(a & b) / len(a | b) >= 0.8
    return norm_text(pred) == norm_text(truth)


def main(out_dir, lab_dir):
    rows, docs = [], []
    for lp in sorted(Path(lab_dir).glob("*.json")):
        op = Path(out_dir) / lp.name
        if not op.exists():
            continue
        out, truth = json.loads(op.read_text()), json.loads(lp.read_text())
        wrong = 0
        for f in FIELDS:
            ok = match(f, out[f]["value"], truth.get(f))
            rows.append((out[f]["confidence"], ok, f))
            wrong += not ok
        docs.append((lp.stem, wrong, out["needs_review"]))
    if not rows:
        print("no matching output/label pairs"); return
    print(f"{'bucket':<12}{'n':>4}{'mean conf':>11}{'accuracy':>10}")
    ece = 0.0
    for lo, hi in BUCKETS:
        b = [r for r in rows if lo <= r[0] < hi]
        if not b:
            continue
        mc, acc = sum(r[0] for r in b) / len(b), sum(r[1] for r in b) / len(b)
        ece += len(b) / len(rows) * abs(mc - acc)
        print(f"[{lo:.2f},{min(hi,1):.2f}) {len(b):>4}{mc:>11.2f}{acc:>10.2f}")
    print(f"\nfields={len(rows)}  accuracy={sum(r[1] for r in rows)/len(rows):.2f}  ECE={ece:.3f}")
    bad = [d for d in docs if d[1]]
    print(f"docs with >=1 wrong field: {len(bad)}/{len(docs)}; of those flagged needs_review: {sum(d[2] for d in bad)}")
    good = [d for d in docs if not d[1]]
    print(f"fully correct docs flagged anyway (false alarms): {sum(d[2] for d in good)}/{len(good)}")
    for stem, wrong, flag in docs:
        if wrong:
            print(f"  {stem}: {wrong} wrong, needs_review={flag}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "outputs", sys.argv[2] if len(sys.argv) > 2 else "labels")
