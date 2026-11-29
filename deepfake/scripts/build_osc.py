"""P4 (replacement, 2026-11-29): build the frozen open-source clone sets EVAL-OSC and CAL-OSC.

Bona fide : Mozilla Common Voice Urdu clips (CC0), real MP3, NOT used as cloning reference.
Spoof     : OmniVoice zero-shot clones of the same speaker saying the SAME sentence, MP3 round-tripped
            (32 kHz mono 48 kbps = the Common Voice format) so format is not a label leak.
Input     : --src folder (default Drive osc_src/) holding  speakers/<spkNN>/*.mp3, speakers/selection.csv,
            clones_manifest.csv, clones_mp3/<clone_id>.mp3   (copied from MyDrive/FYP_OSC_data by the notebook cell)
Output    : Drive processed/{evalosc,calosc}_{e1,e2,e3}.tar, manifests/proc_<set>_<cond>.csv (+ osc_split.json)
            Same preprocessing as build_eval.py (imported, not copied): 7 kHz band-limit, trim, peak-norm, drop < 1 s;
            E1 clean, E2 telephony (8 kHz, 300-3400 Hz, SNR 15 dB), E3 = E2 + Opus 16 kbps.

Pre-declared rules (written BEFORE any model scored these files):
  * clones whose duration is outside 0.5-1.6x the real clip (flag LENGTH_ODD) are dropped TOGETHER with their paired real clip,
    so every kept real clip has exactly one kept clone with the same sentence;
  * speaker split is deterministic: 7 speakers -> CAL-OSC (3 F + 3 M + 1 more, by sha256 order), the rest -> EVAL-OSC;
  * EVAL-OSC is scored once per model; CAL-OSC may be used to calibrate a threshold. Built once: re-running refuses
    unless --force (a rebuilt set must get a new name, Golden rule 5).
Usage: python deepfake/scripts/build_osc.py [--src DIR] [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deepfake.common import (  # noqa: E402
    CFG, DRIVE, LOCAL, atomic_copy, atomic_write_json, ensure_dirs, is_done, log_event, mark_done, sha256_file,
)
from deepfake.scripts import build_eval as BE  # noqa: E402  (same preprocessing code as the LUMS sets)

SR, SEED, MIN_SECONDS = BE.SR, BE.CFG["seed"], BE.MIN_SECONDS
CONDS = ["e1", "e2", "e3"]
OUT = LOCAL / "processed_osc"
N_CAL = 7


def _read(path: str):
    import numpy as np
    import soundfile as sf
    try:
        x, sr = sf.read(path, dtype="float32", always_2d=True)
        return x.mean(axis=1), sr
    except Exception:  # noqa: BLE001  (libsndfile without mp3 support) -> decode with ffmpeg
        raw = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", path, "-f", "f32le", "-ac", "1",
                              "-ar", "32000", "-"], capture_output=True, check=True).stdout
        return np.frombuffer(raw, dtype="float32").copy(), 32000


def _work(job):
    import numpy as np
    import soundfile as sf
    rel, src, split = job
    stem = rel.rsplit(".", 1)[0]
    paths = {c: OUT / split / c / (stem + ".wav") for c in CONDS}
    try:
        if all(p.exists() for p in paths.values()):
            pass
        else:
            x, sr = _read(src)
            x = BE._bandlimit(BE._resample(BE._bandlimit(x, sr), sr, SR), SR)
            x = BE._norm(BE._trim(x))
            if len(x) < MIN_SECONDS * SR:
                return {"relpath": rel, "dropped": f"short_after_trim({len(x) / SR:.2f}s)"}
            outs = {"e1": x}
            outs["e2"] = BE._telephony(x, rel)
            outs["e3"] = BE._opus(outs["e2"], LOCAL / "tmp" / f"opus_{os.getpid()}")
            for c in CONDS:
                paths[c].parent.mkdir(parents=True, exist_ok=True)
                tmp = paths[c].with_name(paths[c].name + ".partial")
                sf.write(tmp, np.clip(outs[c], -1, 1), SR, subtype="PCM_16", format="WAV")
                os.replace(tmp, paths[c])
        rows = {}
        for c, p in paths.items():
            rows[c] = {"n_samples": int(sf.info(p).frames), "wav_sha256": sha256_file(p)}
        return {"relpath": rel, "ok": rows}
    except Exception as e:  # noqa: BLE001
        return {"relpath": rel, "dropped": f"error:{type(e).__name__}:{str(e)[:120]}"}


def split_speakers(spk_gender: dict[str, str]) -> list[str]:
    """Deterministic CAL speakers: sha256 order, quota 3 female + 3 male, then fill to N_CAL."""
    order = sorted(spk_gender, key=lambda s: hashlib.sha256(f"{SEED}|osc|{s}".encode()).hexdigest())
    quota = {"female_feminine": 3, "male_masculine": 3}
    cal = []
    for s in order:
        g = spk_gender[s]
        if quota.get(g, 0) > 0:
            cal.append(s)
            quota[g] -= 1
    for s in order:
        if len(cal) >= N_CAL:
            break
        if s not in cal:
            cal.append(s)
    return sorted(cal)


def main() -> None:
    import pandas as pd
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DRIVE / "osc_src"))
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    src = Path(a.src)
    ensure_dirs()
    if is_done("p4_osc_built") and not a.force:
        sys.exit("EVAL-OSC / CAL-OSC already built and frozen (marker p4_osc_built). Do not rebuild; "
                 "a changed set needs a NEW name. (--force only for a deliberate new version.)")
    cm = pd.read_csv(src / "clones_manifest.csv")
    n_total = len(cm)
    odd = cm[cm.flag != "OK"]
    cm = cm[cm.flag == "OK"].copy()
    print(f"clones: {n_total} total, {len(odd)} excluded ({dict(odd.flag.value_counts())}) together with their paired real clip")

    recs = []
    for r in cm.itertuples():
        fake_src, real_src = src / "clones_mp3" / f"{r.clone_id}.mp3", src / "speakers" / r.speaker / r.real_file
        if not fake_src.exists() or not real_src.exists():
            sys.exit(f"missing audio for {r.clone_id}: {fake_src.exists()=} {real_src.exists()=}")
        recs.append(dict(relpath=f"fake/{r.speaker}/{r.clone_id}.mp3", label="spoof", attack="omnivoice",
                         speaker=r.speaker, src=str(fake_src), gender=r.gender, sentence=r.sentence))
        recs.append(dict(relpath=f"real/{r.speaker}/{r.real_file}", label="bonafide", attack="bonafide",
                         speaker=r.speaker, src=str(real_src), gender=r.gender, sentence=r.sentence))
    df = pd.DataFrame(recs)
    spk_gender = df.groupby("speaker").gender.agg(lambda s: s.mode().iloc[0]).to_dict()
    cal = split_speakers(spk_gender)
    df["split"] = ["calosc" if s in cal else "evalosc" for s in df.speaker]
    atomic_write_json({"seed": SEED, "cal_speakers": cal, "eval_speakers": sorted(set(spk_gender) - set(cal)),
                       "gender": spk_gender, "excluded_clones": odd.clone_id.tolist()}, DRIVE / "manifests" / "osc_split.json")

    summary, dropped_all = [], []
    for split in ["evalosc", "calosc"]:
        d = df[df.split == split].sort_values("relpath")
        print(f"\n=== {split}: {len(d)} files ({d.speaker.nunique()} speakers) -> {CONDS} ===")
        jobs = [(r.relpath, r.src, split) for r in d.itertuples()]
        with mp.Pool(max(1, os.cpu_count() or 2)) as pool:
            results = list(pool.imap(_work, jobs, chunksize=4))
        ok = {r["relpath"]: r["ok"] for r in results if "ok" in r}
        dropped = [(r["relpath"], r["dropped"]) for r in results if "dropped" in r]
        dropped_all += [(split,) + t for t in dropped]
        if any(x[1].startswith("error") for x in dropped):
            sys.exit(f"ERRORS while processing: {[x for x in dropped if x[1].startswith('error')][:5]}")
        d = d[d.relpath.isin(ok)].copy()
        for c in CONDS:
            m = d[["relpath", "label", "attack", "speaker", "split", "gender", "sentence"]].copy()
            m["cond"] = c
            m["n_samples"] = [ok[r][c]["n_samples"] for r in m.relpath]
            m["wav_sha256"] = [ok[r][c]["wav_sha256"] for r in m.relpath]
            man = LOCAL / "tmp" / f"proc_{split}_{c}.csv"
            m.to_csv(man, index=False)
            tarp = LOCAL / "tmp" / f"{split}_{c}.tar"
            BE._tar([(OUT / split / c / (r.rsplit(".", 1)[0] + ".wav"), f"{split}/{c}/" + r.rsplit(".", 1)[0] + ".wav")
                     for r in m.relpath], tarp)
            atomic_copy(man, DRIVE / "manifests" / man.name)
            atomic_copy(tarp, DRIVE / "processed" / tarp.name)
            assert (DRIVE / "processed" / tarp.name).stat().st_size == tarp.stat().st_size, "Drive copy size mismatch"
            summary.append((split, c, len(m), int((m.label == "bonafide").sum()), int((m.label == "spoof").sum()),
                            round(m.n_samples.sum() / SR / 60, 1), sha256_file(man)))
            tarp.unlink()
    mark_done("p4_osc_built", {"cal_speakers": cal, "dropped": len(dropped_all)})
    log_event(f"p4_osc_built: DONE cal={cal} dropped={len(dropped_all)}")

    import numpy as np
    import soundfile as sf
    from scipy.signal import welch
    print("\n========= PASTE EVERYTHING BELOW BACK TO CLAUDE =========")
    print("excluded LENGTH_ODD clones:", len(odd), "| dropped after trim/errors:", len(dropped_all), dropped_all[:5])
    print("CAL speakers :", cal, [spk_gender[s][:1] for s in cal])
    ev = sorted(set(spk_gender) - set(cal))
    print("EVAL speakers:", len(ev), ev, "gender:", dict(pd.Series([spk_gender[s] for s in ev]).value_counts()))
    print(f"{'set':9}{'cond':5}{'files':>7}{'real':>6}{'fake':>6}{'min':>8}  manifest_sha256")
    for s in summary:
        print(f"{s[0]:9}{s[1]:5}{s[2]:>7}{s[3]:>6}{s[4]:>6}{s[5]:>8}  {s[6]}")
    print("\nleak check, E1: energy above 7.2 kHz and mean duration, by label (should be tiny and similar)")
    for lab in ["bonafide", "spoof"]:
        fr, du = [], []
        for split in ["evalosc", "calosc"]:
            for r in df[(df.label == lab) & (df.split == split)].head(60).itertuples():
                p = OUT / split / "e1" / (r.relpath.rsplit(".", 1)[0] + ".wav")
                if p.exists():
                    x, _ = sf.read(p, dtype="float32")
                    f, pxx = welch(x, SR, nperseg=1024)
                    fr.append(float(pxx[f > 7200].sum() / (pxx.sum() + 1e-20)))
                    du.append(len(x) / SR)
        print(f"  {lab:9} n={len(fr)}  hf_energy={np.mean(fr):.2e}  mean_dur={np.mean(du):.2f}s")
    print("=========================================================")


if __name__ == "__main__":
    main()
