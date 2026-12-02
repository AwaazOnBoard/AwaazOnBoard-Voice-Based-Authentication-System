"""D11-B step 2: make OmniVoice clones for the new TRAIN-OSC / DEV-OSC speakers (run in a SCRATCH Colab notebook, T4).

Input : Drive osc2_src/{selection.csv, speakers/<id>/*.mp3}   (from osc2_select.py)
Output: osc2_src/clones_mp3/<clone_id>.mp3   MP3 32 kHz mono 48 kbps = the Common Voice format, so format is not a label leak
        osc2_src/clones_manifest.csv         clone_id, speaker, split, gender, real_file, ref_file, sentence,
                                             dur_real, dur_clone, ratio, flag (OK | LENGTH_ODD)
Each real clip gets ONE clone saying the SAME sentence, prompted by one of the speaker's 3 reference clips (rotated).
Resumable (skips existing clones) and ROUND-ROBIN over speakers (clone #1 of everybody, then #2 ...), so if the session ends early
you still have many different speakers. Same flag rule as the first set: ratio outside 0.5-1.6 -> LENGTH_ODD (dropped later with its real clip).

  python deepfake/scripts/osc2_generate.py --limit 6      # mini test (a few clones, listen to them), then re-run without --limit
  python deepfake/scripts/osc2_generate.py

Use ONLY in a scratch notebook: `pip install omnivoice` may change the torch / transformers versions the detector needs.
Research / defence use only (OmniVoice model card forbids unauthorised cloning): clones stay on Drive, never published.
"""
from __future__ import annotations

import argparse
import csv
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deepfake.common import CFG, DRIVE, LOCAL, ensure_dirs, log_event  # noqa: E402

SEED = CFG["seed"]
RATIO_LO, RATIO_HI = 0.5, 1.6
COLS = ["clone_id", "speaker", "split", "gender", "real_file", "ref_file", "sentence", "dur_real", "dur_clone", "ratio", "flag"]


def to_np(a):
    import numpy as np
    if isinstance(a, (list, tuple)):
        a = a[0]
    if hasattr(a, "detach"):
        a = a.detach().cpu().float().numpy()
    return np.asarray(a, dtype="float32").squeeze()


def to_mp3_32k(x24, dst: Path):
    """float32 mono 24 kHz -> MP3 32 kHz mono 48 kbps (exactly the Common Voice file format)."""
    import numpy as np
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.stem + ".partial.mp3")
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "f32le", "-ar", "24000", "-ac", "1", "-i", "-",
                    "-ar", "32000", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "48k", str(tmp)],
                   input=np.clip(x24, -1, 1).astype("float32").tobytes(), check=True)
    tmp.replace(dst)


def ref_wav16k(src: Path, dst: Path):
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(src), "-ar", "16000", "-ac", "1", str(dst)], check=True)
    return str(dst)


def _h(cid: str, salt: str) -> int:
    import hashlib
    return int(hashlib.sha256(f"{SEED}|{salt}|{cid}".encode()).hexdigest()[:8], 16)


def pm_pair(cid: str) -> bool:
    """Deterministic 50 %: pairs whose training clone is the PACE-MATCHED version (generated and used by build_osc2 --mix)."""
    return _h(cid, "pm") % 2 == 1


def real_speech_seconds(mp3: Path) -> float:
    """Length of the real clip after the same edge-silence trim used in the build (keeps internal pauses)."""
    import numpy as np
    from deepfake.scripts.osc2_select import decode16k
    from deepfake.scripts.build_eval import _trim
    return len(_trim(decode16k(mp3))) / 16000


def main() -> None:
    import pandas as pd
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DRIVE / "osc2_src"))
    ap.add_argument("--limit", type=int, default=0, help="stop after this many NEW clones (mini test)")
    ap.add_argument("--pace-match", action="store_true",
                    help="pace-matched clones: ask OmniVoice for the SAME length as the real clip's trimmed speech (keeps its pauses/pace). "
                         "Writes clones_pm_mp3/ + clones_pm_manifest.csv; the normal set is left untouched")
    ap.add_argument("--allow-cpu", action="store_true", help="mini test only: run on CPU (slow, float32) when no GPU is available")
    a = ap.parse_args()
    ensure_dirs()
    src = Path(a.src)
    sel = pd.read_csv(src / "selection.csv")
    sub, mname = ("clones_pm_mp3", "clones_pm_manifest.csv") if a.pace_match else ("clones_mp3", "clones_manifest.csv")
    man_path = src / mname
    done = set(pd.read_csv(man_path).clone_id) if man_path.exists() else set()

    jobs = []
    for sid, g in sel.groupby("speaker", sort=True):
        refs = g[g.role == "ref"].sort_values("file").reset_index(drop=True)
        real = g[g.role == "real"].sort_values("file").reset_index(drop=True)
        for k, r in real.iterrows():
            ref = refs.iloc[k % len(refs)]
            jobs.append((k, sid, r, ref))
    jobs.sort(key=lambda j: (j[0], j[1]))                           # round-robin: k first, then speaker
    if a.pace_match:
        jobs = [j for j in jobs if pm_pair(f"{j[1]}_{j[0]:02d}")]          # only the pairs that will use the pace-matched clone
    todo = [j for j in jobs if f"{j[1]}_{j[0]:02d}" not in done]
    print(f"{len(jobs)} clones planned, {len(done)} already done, {len(todo)} to go", flush=True)
    if a.limit:
        todo = todo[:a.limit]
    if not todo:
        print("nothing to do")
        return

    import torch
    cpu = not torch.cuda.is_available()
    if cpu and not (a.allow_cpu and 0 < a.limit <= 12):
        sys.exit(f"No usable GPU for torch (torch {torch.__version__}, cuda build {torch.version.cuda}). Either the runtime is not a GPU one "
                 "(Runtime > Change runtime type > T4) or pip replaced torch with a CPU build: run the 'repair torch' cell, then re-run this cell.")
    from omnivoice import OmniVoice
    model = OmniVoice.from_pretrained("k2-fsa/OmniVoice", device_map="cpu" if cpu else "cuda:0",
                                      dtype=torch.float32 if cpu else torch.float16)
    new_file = not man_path.exists()
    t0, n_ok, n_odd = time.time(), 0, 0
    with open(man_path, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if new_file:
            w.writeheader()
        for i, (k, sid, r, ref) in enumerate(todo):
            cid = f"{sid}_{k:02d}"
            refp = ref_wav16k(src / "speakers" / sid / ref.file, LOCAL / "tmp" / "osc2_refs" / f"{sid}_{Path(ref.file).stem}.wav")
            torch.manual_seed(SEED + int(sid[2:]) * 100 + k + (0 if sid.startswith("tr") else 50_000))
            kw = {}
            if a.pace_match:
                kw["duration"] = round(real_speech_seconds(src / "speakers" / sid / r.file), 2) + 0.3
            audio = to_np(model.generate(text=str(r.sentence), ref_audio=refp, ref_text=str(ref.sentence), **kw))
            dur_clone = len(audio) / 24000
            ratio = dur_clone / float(r.dur)
            flag = "OK" if RATIO_LO <= ratio <= RATIO_HI else "LENGTH_ODD"
            to_mp3_32k(audio, src / sub / f"{cid}.mp3")
            w.writerow({"clone_id": cid, "speaker": sid, "split": r.split, "gender": r.gender, "real_file": r.file,
                        "ref_file": ref.file, "sentence": r.sentence, "dur_real": r.dur, "dur_clone": round(dur_clone, 2),
                        "ratio": round(ratio, 3), "flag": flag})
            fh.flush()
            n_ok += flag == "OK"
            n_odd += flag != "OK"
            if (i + 1) % 25 == 0 or i + 1 == len(todo):
                el = time.time() - t0
                print(f"  {i + 1}/{len(todo)}  ok {n_ok}  length_odd {n_odd}  {el / (i + 1):.1f} s/clip  ETA {el / (i + 1) * (len(todo) - i - 1) / 60:.0f} min", flush=True)
    log_event(f"osc2_generate: +{len(todo)} clones")
    allm = pd.read_csv(man_path)
    print("\n========= PASTE EVERYTHING BELOW BACK TO CLAUDE =========")
    print(f"clones total {len(allm)} | flags { {k: int(v) for k, v in allm.flag.value_counts().items()} } | by split { {k: int(v) for k, v in allm.groupby('split').size().items()} }")
    print(f"ratio median {allm.ratio.median():.2f}  p5 {allm.ratio.quantile(.05):.2f}  p95 {allm.ratio.quantile(.95):.2f}")
    print(f"speakers with clones {allm.speaker.nunique()}")
    print("=========================================================")


if __name__ == "__main__":
    main()
