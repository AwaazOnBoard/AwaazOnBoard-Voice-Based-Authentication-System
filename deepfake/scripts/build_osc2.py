"""D11-B step 3: build the clone sets for ft2 and for the unseen-generator test.  CPU is enough.

  python deepfake/scripts/build_osc2.py trainval   # TRAIN-OSC (e1) + DEV-OSC (e1, e2): new Common Voice speakers + OmniVoice clones
  python deepfake/scripts/build_osc2.py xeval      # EVAL-OSCX (e1, e2, e3): the 18 frozen EVAL-OSC speakers, same real clips, XTTS clones

Same preprocessing code as every other set (imported from build_eval.py): 7 kHz band-limit, trim, peak-norm, drop < 1 s;
e2 = telephony (8 kHz, 300-3400 Hz, SNR 15 dB), e3 = e2 + Opus 16 kbps. Clones are MP3 (32 kHz/48 kbps) like Common Voice.

Pre-declared rules (written BEFORE any model sees these sets):
  * LENGTH_ODD clones (duration ratio outside 0.5-1.6) are dropped TOGETHER with their paired real clip;
  * trainval: speakers come from osc2_select.py (never the 25 frozen EVAL/CAL speakers or their sentences);
  * TRAIN-OSC is the only OSC data a model may train on; DEV-OSC is for model selection / threshold only;
  * EVAL-OSCX is scored once per model and never used for training, selection or thresholds. Its real half is the SAME
    audio as EVAL-OSC (identical processed files, verified by sha256 below); only the clones are new (a different generator).
Output: Drive processed/<set>_<cond>.tar + manifests/proc_<set>_<cond>.csv. Refuses to rebuild (marker) unless --force.
"""
from __future__ import annotations

import argparse
import json
import multiprocessing as mp
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deepfake.common import (  # noqa: E402
    DRIVE, LOCAL, atomic_copy, ensure_dirs, is_done, log_event, mark_done, sha256_file,
)
from deepfake.scripts import build_eval as BE  # noqa: E402
from deepfake.scripts import build_osc as BO  # noqa: E402  (reuses its mp3 reader)

SR, MIN_SECONDS = BE.SR, BE.MIN_SECONDS
OUT = LOCAL / "processed_osc2"
MODES = {
    "trainval": {"marker": "p5_osc2_built", "sets": {"trainosc": ["e1"], "devosc": ["e1", "e2"]}},
    "xeval": {"marker": "p5_oscx_built", "sets": {"evaloscx": ["e1", "e2", "e3"]}},
}


def _room_tone(real, sr, seconds=0.4):
    """The quietest contiguous stretch of the real clip (its own mic/room hum, air, noise floor)."""
    import numpy as np
    n = int(0.020 * sr)
    k = len(real) // n
    if k < 5:
        return None
    rms = np.sqrt((real[: k * n].reshape(k, n) ** 2).mean(axis=1))
    w = max(3, min(int(seconds / 0.020), k // 2))
    cs = np.convolve(rms ** 2, np.ones(w), mode="valid")
    i = int(cs.argmin())
    seg = real[i * n:(i + w) * n].astype("float32")
    return seg - seg.mean()


def _add_room_tone(clone, sr_c, real, sr_r):
    """Mix the real clip's own room tone under the (clean) clone, level preserved.
    Tiles forward/backward/forward... (a reversed copy starts where the forward one ended, so there is no click)."""
    import numpy as np
    seg = _room_tone(real, sr_r)
    if seg is None or len(seg) < 100:
        return clone
    if sr_r != sr_c:
        seg = BE._resample(seg, sr_r, sr_c)
    reps = len(clone) // len(seg) + 1
    noise = np.concatenate([seg if k % 2 == 0 else seg[::-1] for k in range(reps)])[: len(clone)]
    return (clone + noise).astype("float32")


def _work(job):
    import numpy as np
    import soundfile as sf
    rel, src, split, conds, noise_src = job
    stem = rel.rsplit(".", 1)[0]
    paths = {c: OUT / split / c / (stem + ".wav") for c in conds}
    try:
        if not all(p.exists() for p in paths.values()):
            x, sr = BO._read(src)
            if noise_src:
                r, sr_r = BO._read(noise_src)
                x = _add_room_tone(x, sr, r, sr_r)
            x = BE._bandlimit(BE._resample(BE._bandlimit(x, sr), sr, SR), SR)
            x = BE._norm(BE._trim(x))
            if len(x) < MIN_SECONDS * SR:
                return {"relpath": rel, "dropped": f"short_after_trim({len(x) / SR:.2f}s)"}
            outs = {"e1": x}
            if "e2" in conds or "e3" in conds:
                outs["e2"] = BE._telephony(x, rel)
            if "e3" in conds:
                outs["e3"] = BE._opus(outs["e2"], LOCAL / "tmp" / f"opus_{os.getpid()}")
            for c in conds:
                paths[c].parent.mkdir(parents=True, exist_ok=True)
                tmp = paths[c].with_name(paths[c].name + ".partial")
                sf.write(tmp, np.clip(outs[c], -1, 1), SR, subtype="PCM_16", format="WAV")
                os.replace(tmp, paths[c])
        return {"relpath": rel, "ok": {c: {"n_samples": int(sf.info(p).frames), "wav_sha256": sha256_file(p)} for c, p in paths.items()}}
    except Exception as e:  # noqa: BLE001
        return {"relpath": rel, "dropped": f"error:{type(e).__name__}:{str(e)[:120]}"}


def records_trainval(src: Path, mix: bool = False):
    """mix=True (D11-B, after the 2026-12-01 listening test): (a) pairs selected by pm_pair() use the PACE-MATCHED clone when it exists
    and is OK (else the normal one); (b) a deterministic 50 % of clones get the paired real clip's room tone mixed in (clones are
    studio-clean, Common Voice reals are not: noise floor would be a free label). Reals are never touched."""
    import pandas as pd
    from deepfake.scripts.osc2_generate import _h, pm_pair
    cm = pd.read_csv(src / "clones_manifest.csv")
    odd = cm[cm.flag != "OK"]
    cm = cm[cm.flag == "OK"]
    pm = {}
    if mix and (src / "clones_pm_manifest.csv").exists():
        p = pd.read_csv(src / "clones_pm_manifest.csv")
        pm = set(p[p.flag == "OK"].clone_id)
    recs = []
    for r in cm.itertuples():
        f, rr = src / "clones_mp3" / f"{r.clone_id}.mp3", src / "speakers" / r.speaker / r.real_file
        attack = "omnivoice"
        if mix and r.clone_id in pm and pm_pair(r.clone_id):
            f, attack = src / "clones_pm_mp3" / f"{r.clone_id}.mp3", "omnivoice_pm"
        if not f.exists() or not rr.exists():
            sys.exit(f"missing audio for {r.clone_id}")
        noisy = mix and _h(r.clone_id, "room") % 2 == 0
        if noisy:
            attack += "_rt"
        split = "trainosc" if r.split == "train" else "devosc"
        recs.append(dict(relpath=f"fake/{r.speaker}/{r.clone_id}.mp3", label="spoof", attack=attack, speaker=r.speaker,
                         split=split, src=str(f), gender=r.gender, sentence=r.sentence, pair=r.clone_id,
                         noise_src=str(rr) if noisy else ""))
        recs.append(dict(relpath=f"real/{r.speaker}/{r.real_file}", label="bonafide", attack="bonafide", speaker=r.speaker,
                         split=split, src=str(rr), gender=r.gender, sentence=r.sentence, pair=r.clone_id, noise_src=""))
    return pd.DataFrame(recs), odd


def records_xeval(src: Path):
    import pandas as pd
    sp = json.loads((DRIVE / "manifests" / "osc_split.json").read_text())
    ev = set(sp["eval_speakers"])
    cm = pd.read_csv(src / "clones_xtts_manifest.csv")
    cm = cm[cm.speaker.isin(ev)]
    odd = cm[cm.flag != "OK"]
    cm = cm[cm.flag == "OK"]
    recs = []
    for r in cm.itertuples():
        f, rr = src / "clones_xtts_mp3" / f"{r.clone_id}.mp3", src / "speakers" / r.speaker / r.real_file
        if not f.exists() or not rr.exists():
            sys.exit(f"missing audio for {r.clone_id}")
        recs.append(dict(relpath=f"fake/{r.speaker}/{r.clone_id}.mp3", label="spoof", attack="xtts", speaker=r.speaker,
                         split="evaloscx", src=str(f), gender=r.gender, sentence=r.sentence, pair=r.clone_id))
        recs.append(dict(relpath=f"real/{r.speaker}/{r.real_file}", label="bonafide", attack="bonafide", speaker=r.speaker,
                         split="evaloscx", src=str(rr), gender=r.gender, sentence=r.sentence, pair=r.clone_id))
    return pd.DataFrame(recs), odd


def main() -> None:
    import pandas as pd
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=list(MODES))
    ap.add_argument("--src", default=None, help="default: Drive osc2_src (trainval) or osc_src (xeval)")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--mix", action="store_true", help="trainval only: pace-matched clones for half the pairs + room tone on half the clones (see records_trainval)")
    a = ap.parse_args()
    cfg = MODES[a.mode]
    ensure_dirs()
    if is_done(cfg["marker"]) and not a.force:
        sys.exit(f"{a.mode} sets already built (marker {cfg['marker']}). A changed set needs a NEW name (Golden rule 5).")
    src = Path(a.src or DRIVE / ("osc2_src" if a.mode == "trainval" else "osc_src"))
    df, odd = records_trainval(src, a.mix) if a.mode == "trainval" else records_xeval(src)
    if "noise_src" not in df.columns:
        df["noise_src"] = ""
    print(f"{a.mode}: {len(df)} files; {len(odd)} clones excluded as LENGTH_ODD (their real clips too)")

    summary, dropped_all = [], []
    for split, conds in cfg["sets"].items():
        d = df[df.split == split].sort_values("relpath")
        print(f"\n=== {split}: {len(d)} files ({d.speaker.nunique()} speakers) -> {conds} ===", flush=True)
        with mp.Pool(max(1, os.cpu_count() or 2)) as pool:
            res = list(pool.imap(_work, [(r.relpath, r.src, split, conds, r.noise_src or None) for r in d.itertuples()], chunksize=4))
        ok = {r["relpath"]: r["ok"] for r in res if "ok" in r}
        drop = [(r["relpath"], r["dropped"]) for r in res if "dropped" in r]
        if any(x[1].startswith("error") for x in drop):
            sys.exit(f"ERRORS: {[x for x in drop if x[1].startswith('error')][:5]}")
        dropped_all += [(split,) + t for t in drop]
        # keep pairs together: if either side was dropped (too short after trim), drop both
        d = d[d.relpath.isin(ok)].copy()
        both = d.groupby("pair").relpath.transform("size") == 2
        if (~both).any():
            print(f"  dropping {(~both).sum()} unpaired files (partner dropped after trim)")
        d = d[both]
        for c in conds:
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
                            m.speaker.nunique(), round(m.n_samples.sum() / SR / 60, 1), sha256_file(man)))
            tarp.unlink()

    shared = None
    if a.mode == "xeval" and (DRIVE / "manifests" / "proc_evalosc_e1.csv").exists():   # real half must be byte-identical to EVAL-OSC's processed real clips
        ref = pd.read_csv(DRIVE / "manifests" / "proc_evalosc_e1.csv").set_index("relpath").wav_sha256
        mine = pd.read_csv(DRIVE / "manifests" / "proc_evaloscx_e1.csv")
        mine = mine[mine.label == "bonafide"].set_index("relpath").wav_sha256
        common = mine.index.intersection(ref.index)
        shared = (int((mine.loc[common] == ref.loc[common]).sum()), len(mine))
    mark_done(cfg["marker"], {"dropped": len(dropped_all)})
    log_event(f"{cfg['marker']}: DONE dropped={len(dropped_all)}")

    import numpy as np
    import soundfile as sf
    from scipy.signal import welch
    print("\n========= PASTE EVERYTHING BELOW BACK TO CLAUDE =========")
    print(f"mode {a.mode} | LENGTH_ODD excluded {len(odd)} | dropped after trim/errors {len(dropped_all)} {dropped_all[:4]}")
    print(f"{'set':10}{'cond':5}{'files':>7}{'real':>6}{'fake':>6}{'spk':>5}{'min':>8}  manifest_sha256")
    for s in summary:
        print(f"{s[0]:10}{s[1]:5}{s[2]:>7}{s[3]:>6}{s[4]:>6}{s[5]:>5}{s[6]:>8}  {s[7]}")
    if shared:
        print(f"real clips identical to EVAL-OSC e1 files: {shared[0]} of {shared[1]}")
    print("\nleak check, E1 (energy above 7.2 kHz, mean duration; should be tiny and similar)")
    for split in cfg["sets"]:
        for lab in ["bonafide", "spoof"]:
            fr, du = [], []
            for r in df[(df.label == lab) & (df.split == split)].head(80).itertuples():
                p = OUT / split / "e1" / (r.relpath.rsplit(".", 1)[0] + ".wav")
                if p.exists():
                    x, _ = sf.read(p, dtype="float32")
                    f, pxx = welch(x, SR, nperseg=1024)
                    fr.append(float(pxx[f > 7200].sum() / (pxx.sum() + 1e-20)))
                    du.append(len(x) / SR)
            if fr:
                print(f"  {split:9} {lab:9} n={len(fr)}  hf_energy={np.mean(fr):.2e}  mean_dur={np.mean(du):.2f}s")
    print("=========================================================")


if __name__ == "__main__":
    main()
