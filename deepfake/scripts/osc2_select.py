"""D11-B step 1: pick NEW Common Voice Urdu speakers for the clone TRAINING / DEV sets (TRAIN-OSC, DEV-OSC).

Reads the Common Voice tar on Drive (FYP_OSC_data/cv_urdu.tar.gz), never touches the 25 speakers that are frozen as
EVAL-OSC / CAL-OSC, never reuses their sentences, and keeps only speakers whose clips all sound like ONE person
(base public ECAPA check, same rules as for the first 25). Output = Drive osc2_src/ :
    speakers/<trNNN|dvNNN>/<clip>.mp3     3 reference clips (cloning prompt only) + 12 real clips (bona fide, each gets a clone)
    selection.csv                         speaker, split, gender, file, role(ref|real), dur, cos, sentence
    osc2_speakers.json                    counts + rules (no Common Voice client_id is stored, only an anonymous hash)
Deterministic: candidate order = sha256(seed|osc2|client_id). Re-running reuses finished work (resumable).

  python deepfake/scripts/osc2_select.py [--n-train 150] [--n-dev 30]

Ethics (same as the first set): research / defence use only, CC0 source audio stays on Drive, no attempt to identify anyone.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deepfake.common import CFG, DRIVE, LOCAL, atomic_write_json, ensure_dirs, log_event  # noqa: E402

SEED = CFG["seed"]
MDRIVE = DRIVE.parent                                   # /content/drive/MyDrive
MIN_CLIPS_AFTER_EXCLUSION = 20
MAX_CLIPS_PER_SPEAKER = 40
N_REF, N_REAL = 3, 12
DUR_MIN, DUR_MAX, REF_MIN = 2.5, 12.0, 3.0
COS_CLIP, COS_MEDIAN, MIN_KEPT = 0.45, 0.55, 15          # identical to the rules used for the first 25 speakers


def _h(*parts) -> str:
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()


def decode16k(path):
    """MP3 -> float32 mono 16 kHz via ffmpeg (always works, independent of libsndfile mp3 support)."""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "1",
                          "-ar", "16000", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype="float32").copy()


def load_ecapa(device):
    try:
        from speechbrain.inference.speaker import EncoderClassifier
    except ImportError:                                  # speechbrain < 1.0
        from speechbrain.pretrained import EncoderClassifier
    clf = EncoderClassifier.from_hparams(source="speechbrain/spkrec-ecapa-voxceleb",
                                         savedir=str(LOCAL / "tmp" / "ecapa_base"), run_opts={"device": device})

    def embed(x):
        import torch
        with torch.inference_mode():
            e = clf.encode_batch(torch.from_numpy(x)[None].to(device)).squeeze().float().cpu().numpy()
        return e / (float((e ** 2).sum()) ** 0.5 + 1e-9)
    return embed


def check_speaker(files, embed):
    """Return (ok, rows). rows = per kept clip dict(file, dur, cos). Rules = the first-25 rules."""
    import numpy as np
    rows, embs = [], []
    for f in files:
        x = decode16k(f)
        dur = len(x) / 16000
        if not (DUR_MIN <= dur <= DUR_MAX) or float(np.sqrt((x ** 2).mean())) < 1e-3 or float((np.abs(x) < 1e-6).mean()) > 0.2:
            continue
        rows.append({"file": f.name, "dur": round(dur, 2)})
        embs.append(embed(x))
    if len(rows) < MIN_KEPT:
        return False, [], "too_few_usable_clips"
    E = np.stack(embs)
    cen = E.mean(0)
    cen /= np.linalg.norm(cen) + 1e-9
    cos = E @ cen
    keep = [dict(r, cos=round(float(c), 4)) for r, c in zip(rows, cos) if c >= COS_CLIP]
    if len(keep) < MIN_KEPT:
        return False, [], "too_few_after_cos"
    med = float(np.median([k["cos"] for k in keep]))
    if med < COS_MEDIAN:
        return False, [], f"median_cos_{med:.2f}"
    return True, keep, f"median_cos_{med:.2f}"


def read_validated(tar_path: Path):
    import pandas as pd
    with tarfile.open(tar_path, "r|gz") as tf:
        for m in tf:
            if m.isfile() and Path(m.name).name == "validated.tsv" and "/ur/" in "/" + m.name:
                data = tf.extractfile(m).read()
                return pd.read_csv(io.BytesIO(data), sep="\t", quoting=3, low_memory=False)
    raise SystemExit("validated.tsv not found in the tar")


def extract_clips(tar_path: Path, names: set[str], dst: Path):
    dst.mkdir(parents=True, exist_ok=True)
    left = {n for n in names if not (dst / n).exists()}
    print(f"  extracting {len(left)} of {len(names)} clips from the tar (one pass over ~5.8 GB, a few minutes) ...", flush=True)
    if not left:
        return
    with tarfile.open(tar_path, "r|gz") as tf:
        for m in tf:
            if not m.isfile():
                continue
            b = Path(m.name).name
            if b in left:
                (dst / b).write_bytes(tf.extractfile(m).read())
                left.discard(b)
                if not left:
                    break
    if left:
        print(f"  WARNING: {len(left)} clips not found in the tar (ignored)")


def main() -> None:
    import pandas as pd
    ap = argparse.ArgumentParser()
    ap.add_argument("--cv-tar", default=str(MDRIVE / "FYP_OSC_data" / "cv_urdu.tar.gz"))
    ap.add_argument("--orig-dir", default=str(MDRIVE / "FYP_OSC_data" / "speakers"),
                    help="folder with the ORIGINAL 25 speakers' clips (their clients + sentences are excluded)")
    ap.add_argument("--n-train", type=int, default=150)
    ap.add_argument("--n-dev", type=int, default=30)
    ap.add_argument("--out", default=str(DRIVE / "osc2_src"))
    a = ap.parse_args()
    ensure_dirs()
    out, scratch = Path(a.out), LOCAL / "osc2_raw"
    if (out / "selection.csv").exists():
        sys.exit(f"{out}/selection.csv exists: speakers are already selected. Do not reselect (clones may depend on it).")

    if not Path(a.cv_tar).exists():
        here = Path(a.cv_tar).parent
        sys.exit(f"{a.cv_tar} not found. Files in {here}: {sorted(p.name for p in here.glob('*'))[:20]} -> pass the right one with --cv-tar")
    df = read_validated(Path(a.cv_tar))
    print(f"validated.tsv: {len(df)} rows | columns {list(df.columns)[:14]}", flush=True)
    for c in ("up_votes", "down_votes"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
            print(f"  {c}: non-null {int(df[c].notna().sum())}, min {df[c].min()}, max {df[c].max()}")
    df["base"] = df["path"].map(lambda p: Path(str(p)).name)
    n_all = len(df)
    df = df[(df.up_votes >= 2) & (df.down_votes == 0)].copy()
    if not len(df):
        sys.exit(f"vote filter removed all {n_all} rows. Show the validated.tsv / up_votes / down_votes lines above to Claude.")
    orig_names = {p.name for p in Path(a.orig_dir).rglob("*.mp3")}
    orig_rows = df[df.base.isin(orig_names)]
    orig_clients = set(orig_rows.client_id)
    print(f"validated+voted clips {len(df)} | original clip files found {len(orig_names)} | matched to rows {len(orig_rows)} "
          f"| original speakers {len(orig_clients)} (expected 25)")
    if len(orig_clients) != 25:
        sys.exit("Could not identify exactly the 25 original speakers from their file names. STOP and show this to Claude: "
                 f"sample names {sorted(orig_names)[:5]}")
    orig_sent = set(orig_rows.sentence.astype(str))
    df = df[~df.client_id.isin(orig_clients) & ~df.sentence.astype(str).isin(orig_sent)]
    cnt = df.groupby("client_id").size()
    cand = [c for c in cnt[cnt >= MIN_CLIPS_AFTER_EXCLUSION].index]
    cand.sort(key=lambda c: _h(SEED, "osc2", c))
    print(f"candidate speakers (>= {MIN_CLIPS_AFTER_EXCLUSION} clips, original speakers and sentences excluded): {len(cand)}")
    need = a.n_train + a.n_dev
    if len(cand) < need:
        print(f"WARNING: only {len(cand)} candidates for {need} requested; will use what passes.")

    pick = {}
    for c in cand:
        g = df[df.client_id == c].sort_values("base", key=lambda s: s.map(lambda b: _h(SEED, c, b))).head(MAX_CLIPS_PER_SPEAKER)
        pick[c] = g
    extract_clips(Path(a.cv_tar), {b for g in pick.values() for b in g.base}, scratch)

    import torch
    embed = load_ecapa("cuda" if torch.cuda.is_available() else "cpu")
    chosen, failed = [], {}
    for c in cand:
        if len(chosen) >= need:
            break
        g = pick[c]
        files = [scratch / b for b in g.base if (scratch / b).exists()]
        ok, keep, why = check_speaker(files, embed)
        if not ok:
            cat = "median_cos_too_low" if why.startswith("median") else why
            failed[cat] = failed.get(cat, 0) + 1
            continue
        meta = g.set_index("base")
        seen, uniq = set(), []
        for k in sorted(keep, key=lambda k: k["file"]):          # one clip per sentence
            s = str(meta.loc[k["file"], "sentence"]).strip()
            if s not in seen:
                seen.add(s)
                uniq.append(dict(k, sentence=s))
        refs = sorted([k for k in uniq if k["dur"] >= REF_MIN], key=lambda k: -k["cos"])[:N_REF]
        ref_names = {r["file"] for r in refs}
        real = [k for k in uniq if k["file"] not in ref_names][:N_REAL]
        if len(refs) < N_REF or len(real) < N_REAL:
            failed["not_enough_refs_or_real"] = failed.get("not_enough_refs_or_real", 0) + 1
            continue
        gender = str(meta.loc[real[0]["file"], "gender"]) if "gender" in meta.columns else "unknown"
        chosen.append({"anon": _h("anon", c)[:10], "gender": gender if gender != "nan" else "unknown",
                       "refs": refs, "real": real})
        if len(chosen) % 20 == 0:
            print(f"  {len(chosen)} speakers accepted so far ...", flush=True)

    n_tr = a.n_train if len(chosen) >= need else int(len(chosen) * a.n_train / need)   # keep the train:dev ratio if short
    rows, summary = [], []
    for i, s in enumerate(chosen):
        split = "train" if i < n_tr else "dev"
        sid = (f"tr{i + 1:03d}" if split == "train" else f"dv{i - n_tr + 1:03d}")
        d = out / "speakers" / sid
        d.mkdir(parents=True, exist_ok=True)
        for role, items in (("ref", s["refs"]), ("real", s["real"])):
            for k in items:
                shutil.copyfile(scratch / k["file"], d / k["file"])
                rows.append({"speaker": sid, "split": split, "gender": s["gender"], "file": k["file"], "role": role,
                             "dur": k["dur"], "cos": k["cos"], "sentence": k["sentence"]})
        summary.append((sid, split, s["gender"]))
    sel = pd.DataFrame(rows)
    info = {"seed": SEED, "n_train": int(sum(1 for x in summary if x[1] == "train")),
            "n_dev": int(sum(1 for x in summary if x[1] == "dev")), "candidates": len(cand), "failed": failed,
            "rules": {"clip_dur": [DUR_MIN, DUR_MAX], "cos_clip": COS_CLIP, "cos_median": COS_MEDIAN, "min_kept": MIN_KEPT,
                      "refs": N_REF, "real_per_speaker": N_REAL, "excluded": "25 original speakers + all their sentences"},
            "gender": {sp: {str(k): int(v) for k, v in pd.Series([g for (_, s2, g) in summary if s2 == sp]).value_counts().items()}
                       for sp in ("train", "dev")}}
    atomic_write_json(info, out / "osc2_speakers.json")
    sel.to_csv(out / "selection.csv", index=False)               # written LAST: its existence = "selection finished"
    log_event(f"osc2_select: {info['n_train']} train + {info['n_dev']} dev speakers")
    print("\n========= PASTE EVERYTHING BELOW BACK TO CLAUDE =========")
    print(json.dumps(info, indent=1))
    print(f"files: {len(sel)} ({(sel.role == 'real').sum()} real + {(sel.role == 'ref').sum()} ref) in {out}")
    print(f"median cos per split: {sel.groupby('split').cos.median().round(3).to_dict()}")
    print("=========================================================")


if __name__ == "__main__":
    main()
