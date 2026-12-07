"""
scripts/fill_paper.py
─────────────────────
Reads results/metrics.json and replaces every placeholder token
([ACC_RANDOM], [GAP], etc.) in paper/paper.md.

Fails LOUDLY (non-zero exit) if any placeholder remains unfilled.
Run this after Checkpoint G once you have real results.

Usage:
  python scripts/fill_paper.py
  python scripts/fill_paper.py --metrics results/metrics.json --paper paper/paper.md
"""

import argparse
import json
import re
import sys
from pathlib import Path


def load_metrics(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        sys.exit(f"ERROR: metrics file not found at '{path}'. Did you complete Checkpoint G?")
    return json.loads(p.read_text())


def build_substitution_map(metrics: dict) -> dict:
    """
    Extract values from metrics.json and map them to paper placeholder tokens.
    Returns a dict: { "[TOKEN]": "value_string" }
    """
    runs = metrics.get("runs", [])
    loc  = metrics.get("localization", {})

    def find_run(split_type):
        matches = [r for r in runs if r["split_type"] == split_type]
        return matches[-1] if matches else {}

    rand = find_run("random")
    pat  = find_run("patient")

    def pct(v):
        if v is None:
            return None
        return f"{v*100:.1f}\\%"

    def fmt(v, decimals=4):
        return f"{v:.{decimals}f}" if v is not None else None

    acc_r  = rand.get("accuracy")
    acc_p  = pat.get("accuracy")
    gap    = (acc_r - acc_p) if (acc_r is not None and acc_p is not None) else None
    f1_r   = rand.get("macro_f1")
    f1_p   = pat.get("macro_f1")

    # Per-class recall
    pcr_r  = rand.get("per_class_recall", {})
    pcr_p  = pat.get("per_class_recall", {})

    # Leakage count (stored in run metadata)
    n_shared = rand.get("n_pids_shared", "N/A")

    subs = {
        "[ACC_RANDOM]":           pct(acc_r),
        "[ACC_PATIENT]":          pct(acc_p),
        "[GAP]":                  pct(gap) if gap is not None else None,
        "[GAP_PP]":               f"{gap*100:.1f}" if gap is not None else None,
        "[F1_RANDOM]":            fmt(f1_r, 3),
        "[F1_PATIENT]":           fmt(f1_p, 3),
        "[AUC_RANDOM]":           fmt(rand.get("roc_auc_ovr_macro"), 3),
        "[AUC_PATIENT]":          fmt(pat.get("roc_auc_ovr_macro"), 3),
        "[RECALL_MEN_RANDOM]":    pct(pcr_r.get("meningioma")),
        "[RECALL_GLIO_RANDOM]":   pct(pcr_r.get("glioma")),
        "[RECALL_PIT_RANDOM]":    pct(pcr_r.get("pituitary")),
        "[RECALL_MEN_PATIENT]":   pct(pcr_p.get("meningioma")),
        "[RECALL_GLIO_PATIENT]":  pct(pcr_p.get("glioma")),
        "[RECALL_PIT_PATIENT]":   pct(pcr_p.get("pituitary")),
        "[PG_HIT]":               pct(loc.get("pointing_game_hit_rate")),
        "[IOU]":                  fmt(loc.get("binarized_iou"), 3),
        "[N_PATIENTS_SHARED]":    str(n_shared),
        "[N_TRAIN_SLICES_RAND]":  str(rand.get("n_train", "N/A")),
        "[N_TEST_SLICES_RAND]":   str(rand.get("n_test", "N/A")),
        "[N_TRAIN_SLICES_PAT]":   str(pat.get("n_train", "N/A")),
        "[N_TEST_SLICES_PAT]":    str(pat.get("n_test", "N/A")),
        "[N_LOC_SLICES]":         str(loc.get("n_slices_evaluated", "N/A")),
        "[IOU_THRESH_PCT]":       str(loc.get("iou_threshold_percentile", 80)),
        "[SEED]":                 str(rand.get("seed", 42)),
    }

    # Remove None values — they'll be flagged as missing
    return {k: v for k, v in subs.items() if v is not None}


def fill_paper(paper_path: str, subs: dict) -> str:
    text = Path(paper_path).read_text(encoding="utf-8")
    for token, value in subs.items():
        text = text.replace(token, value)
    return text


def check_unfilled(text: str):
    """Find any remaining [ALL_CAPS] placeholders and report them."""
    remaining = re.findall(r"\[[A-Z][A-Z0-9_]*\]", text)
    ignore = {"[VERIFY]", "[PLACEHOLDER]"}
    return [tok for tok in set(remaining) if tok not in ignore and not tok.startswith("[REPLACE")]


def main():
    p = argparse.ArgumentParser(description="Fill paper placeholders from metrics.json")
    p.add_argument("--metrics", default="results/metrics.json")
    p.add_argument("--paper",   default="paper/paper.md")
    p.add_argument("--out",     default=None,
                   help="Output path (default: overwrites paper.md)")
    args = p.parse_args()

    print(f"Loading metrics from: {args.metrics}")
    metrics = load_metrics(args.metrics)

    print("Building substitution map ...")
    subs = build_substitution_map(metrics)
    print(f"  {len(subs)} tokens ready for substitution")

    print(f"Filling paper: {args.paper}")
    filled = fill_paper(args.paper, subs)

    unfilled = check_unfilled(filled)
    if unfilled:
        print("\nERROR: The following placeholders were NOT filled:")
        for tok in sorted(unfilled):
            print(f"     {tok}")
        print("\nMake sure results/metrics.json contains all required keys.")
        print("Check that training + evaluation + localization all completed.")
        sys.exit(1)

    out_path = args.out or args.paper
    Path(out_path).write_text(filled, encoding="utf-8")
    print(f"\n[OK] Paper filled successfully -> {out_path}")
    print(f"   Tokens replaced: {len(subs)}")


if __name__ == "__main__":
    main()
