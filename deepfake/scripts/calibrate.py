"""Pick the deployment threshold for the backend detector from CAL-OSC scores (never from EVAL sets).

Run evaluate.py first with a NEW run name so the frozen ft2 results stay untouched, e.g.
  python deepfake/scripts/evaluate.py --run ft2_cal --ckpt <Drive>/checkpoints/ft2/ft2_best.pt \
         --sets dev:e2,calosc:e1,calosc:e2,calosc:e3 --allow-cpu
then
  python deepfake/scripts/calibrate.py --run ft2_cal

Prints, for CAL-OSC pooled over E1-E3 and per condition: EER threshold, and the thresholds that keep the
bona-fide reject rate at <= 5 % and <= 10 % (with the spoof-accept rate they cost). Also compares the current
dev:e2 tau (-0.8783 for ft2). Writes results/<run>/calibration.json. Score = log-odds, real iff score > tau.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
import numpy as np  # noqa: E402

from deepfake.common import DRIVE, atomic_write_json, now  # noqa: E402
from deepfake.metrics import auc, eer, rates_at  # noqa: E402


def tau_for_bona_reject(bona: np.ndarray, target: float) -> float:
    """Largest tau with bona-fide reject rate (score <= tau) <= target."""
    s = np.sort(np.asarray(bona, float))
    k = int(np.floor(target * len(s)))          # at most k bona-fide scores may be <= tau
    return float(s[k] - 1e-4) if k < len(s) else float(s[-1])


def report(name: str, b: np.ndarray, s: np.ndarray, extra_taus: dict) -> dict:
    e, t_eer = eer(b, s)
    taus = {"eer": t_eer, "bfrej5": tau_for_bona_reject(b, 0.05), "bfrej10": tau_for_bona_reject(b, 0.10), **extra_taus}
    out = {"n_bona": int(len(b)), "n_spoof": int(len(s)), "eer": e, "auc": auc(b, s), "taus": {}}
    print(f"\n{name}: n={len(b)}/{len(s)}  EER {100 * e:.2f} %  AUC {out['auc']:.3f}")
    print(f"  {'threshold':>22}{'tau':>9}{'BFrej%':>8}{'SPacc%':>8}")
    for k, t in taus.items():
        r = rates_at(b, s, t)
        out["taus"][k] = {"tau": t, **r}
        print(f"  {k:>22}{t:9.4f}{100 * r['bona_reject_rate']:8.2f}{100 * r['spoof_accept_rate']:8.2f}")
    return out


def main() -> None:
    import pandas as pd
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="ft2_cal")
    ap.add_argument("--dev-tau", type=float, default=-0.8783, help="current tau (dev:e2 EER) for comparison")
    ap.add_argument("--col", default="score_primary")
    a = ap.parse_args()
    run_dir = DRIVE / "results" / a.run
    dfs = {}
    for c in ("e1", "e2", "e3"):
        p = run_dir / f"scores_calosc_{c}.csv"
        if not p.exists():
            sys.exit(f"missing {p}: run evaluate.py with --sets dev:e2,calosc:e1,calosc:e2,calosc:e3 first")
        dfs[c] = pd.read_csv(p)
    res = {"run": a.run, "date": now(), "col": a.col, "dev_tau": a.dev_tau, "sets": {}}
    pooled = pd.concat(dfs.values())
    for name, df in [("CAL-OSC pooled E1-E3", pooled)] + [(f"CAL-OSC {c.upper()}", d) for c, d in dfs.items()]:
        b = df.loc[df.label == "bonafide", a.col].values
        s = df.loc[df.label == "spoof", a.col].values
        res["sets"][name] = report(name, b, s, {"dev_e2_tau (current)": a.dev_tau})
    rec = res["sets"]["CAL-OSC pooled E1-E3"]["taus"]["bfrej5"]["tau"]
    res["recommended_backend_tau"] = rec
    atomic_write_json(res, run_dir / "calibration.json")
    print("\n========= PASTE EVERYTHING ABOVE BACK TO CLAUDE =========")
    print(f"Suggested backend setting (pooled CAL-OSC, bona-fide reject <= 5 %): AWAAZ_SPOOF_THRESHOLD={rec:.4f}")


if __name__ == "__main__":
    main()
