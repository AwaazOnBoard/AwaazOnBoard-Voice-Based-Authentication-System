"""D11-B step 4 (unseen-generator test): make XTTS-v2-Urdu clones of the 18 frozen EVAL-OSC speakers' sentences.

Why: ft2 will be trained on OmniVoice clones. To know whether it catches clone makers it has NEVER seen, the exam needs a different
generator. This one is an autoregressive GPT-style model (XTTS-v2 community Urdu fine-tune, HF suhaibrashid17/XTTS-v2-Urdu-FT, MIT
licence as listed on its page), architecturally unlike OmniVoice (masked-diffusion). The real half of the exam is the SAME real clips as
EVAL-OSC; only the clones are new.

Input : Drive osc_src/{clones_manifest.csv, speakers/<spk>/*.mp3}, manifests/osc_split.json   (the frozen first set)
Output: osc_src/clones_xtts_mp3/<clone_id>.mp3   (MP3 32 kHz/48 kbps like Common Voice)   +   osc_src/clones_xtts_manifest.csv
Cloning prompt = up to 3 UNPAIRED clips of the speaker (never one of the scored real clips), 3-12 s each.

Run in its OWN fresh Colab runtime, then discard it:  `pip install coqui-tts` can replace torch / transformers versions that the detector needs.
  python deepfake/scripts/gen_xtts_eval.py --limit 6     # mini test, then listen + run clone_quality.py, then re-run without --limit
Research / defence use only; clones stay on Drive and are never published.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deepfake.common import CFG, DRIVE, LOCAL, ensure_dirs, log_event  # noqa: E402
from deepfake.scripts.osc2_generate import RATIO_HI, RATIO_LO, to_mp3_32k, to_np  # noqa: E402

REPO_ID = "suhaibrashid17/XTTS-v2-Urdu-FT"
SEED = CFG["seed"]
COLS = ["clone_id", "speaker", "gender", "real_file", "ref_files", "sentence", "dur_real", "dur_clone", "ratio", "flag"]


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def load_xtts():
    """Download the fine-tune, apply the tokenizer patch its model card requires, load on GPU."""
    import torch
    from huggingface_hub import snapshot_download
    from TTS.tts.configs.xtts_config import XttsConfig
    from TTS.tts.layers.xtts import tokenizers as tok_mod
    from TTS.tts.models.xtts import Xtts
    d = Path(snapshot_download(REPO_ID))
    shutil.copyfile(d / "tokenizers.py", tok_mod.__file__)          # "replace tokenizers.py with the one in this repo"
    import importlib
    importlib.reload(tok_mod)
    cfg = XttsConfig()
    cfg.load_json(str(d / "config.json"))
    model = Xtts.init_from_config(cfg)
    model.load_checkpoint(cfg, checkpoint_path=str(d / "model.pth"), vocab_path=str(d / "vocab.json"), use_deepspeed=False)
    model.to("cuda" if torch.cuda.is_available() else "cpu")
    return model


def conditioning(model, ref_wavs):
    return model.get_conditioning_latents(audio_path=[str(p) for p in ref_wavs], gpt_cond_len=model.config.gpt_cond_len,
                                          max_ref_length=model.config.max_ref_len, sound_norm_refs=model.config.sound_norm_refs)


def synth(model, text, latents):
    cond, spk = latents
    out = model.inference(text=text, language="ur", gpt_cond_latent=cond, speaker_embedding=spk, temperature=0.1,
                          length_penalty=0.1, repetition_penalty=10.0, top_k=10, top_p=0.3)
    return to_np(out["wav"])


def pick_refs(src: Path, spk: str, paired: set[str]):
    refs = []
    for f in sorted((src / "speakers" / spk).glob("*.mp3")):
        if f.name in paired:
            continue
        d = duration(f)
        if 3.0 <= d <= 12.0:
            refs.append(f)
        if len(refs) == 3:
            break
    return refs


def main() -> None:
    import pandas as pd
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DRIVE / "osc_src"))
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    ensure_dirs()
    src = Path(a.src)
    ev = set(json.loads((DRIVE / "manifests" / "osc_split.json").read_text())["eval_speakers"])
    cm = pd.read_csv(src / "clones_manifest.csv")
    cm = cm[(cm.flag == "OK") & cm.speaker.isin(ev)].sort_values(["speaker", "clone_id"])
    paired = set(pd.read_csv(src / "clones_manifest.csv").real_file)
    man_path = src / "clones_xtts_manifest.csv"
    done = set(pd.read_csv(man_path).clone_id) if man_path.exists() else set()
    todo = cm[~cm.clone_id.isin(done)]
    if a.limit:                                                    # spread the mini test over several speakers
        todo = todo.groupby("speaker").head(1).head(a.limit)
    print(f"{len(cm)} EVAL-OSC pairs, {len(done)} done, {len(todo)} to generate", flush=True)
    if not len(todo):
        return

    import torch
    model = load_xtts()
    new_file = not man_path.exists()
    cache, t0, n = {}, time.time(), 0
    with open(man_path, "a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLS)
        if new_file:
            w.writeheader()
        for r in todo.itertuples():
            if r.speaker not in cache:
                refs = pick_refs(src, r.speaker, paired)
                if len(refs) < 1:
                    sys.exit(f"no usable cloning prompt for {r.speaker}")
                wavs = []
                for f in refs:
                    p = LOCAL / "tmp" / "xtts_refs" / f"{r.speaker}_{f.stem}.wav"
                    p.parent.mkdir(parents=True, exist_ok=True)
                    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(f), "-ar", "24000", "-ac", "1", str(p)], check=True)
                    wavs.append(p)
                cache[r.speaker] = (conditioning(model, wavs), [f.name for f in refs])
            lat, ref_names = cache[r.speaker]
            torch.manual_seed(SEED + n)
            audio = synth(model, str(r.sentence), lat)
            dur_real = duration(src / "speakers" / r.speaker / r.real_file)
            dur_clone = len(audio) / 24000
            ratio = dur_clone / dur_real
            flag = "OK" if RATIO_LO <= ratio <= RATIO_HI else "LENGTH_ODD"
            to_mp3_32k(audio, src / "clones_xtts_mp3" / f"{r.clone_id}.mp3")
            w.writerow({"clone_id": r.clone_id, "speaker": r.speaker, "gender": r.gender, "real_file": r.real_file,
                        "ref_files": ";".join(ref_names), "sentence": r.sentence, "dur_real": round(dur_real, 2),
                        "dur_clone": round(dur_clone, 2), "ratio": round(ratio, 3), "flag": flag})
            fh.flush()
            n += 1
            if n % 25 == 0 or n == len(todo):
                el = time.time() - t0
                print(f"  {n}/{len(todo)}  {el / n:.1f} s/clip  ETA {el / n * (len(todo) - n) / 60:.0f} min", flush=True)
    log_event(f"gen_xtts_eval: +{n} clones")
    allm = pd.read_csv(man_path)
    print("\n========= PASTE EVERYTHING BELOW BACK TO CLAUDE =========")
    print(f"xtts clones {len(allm)} | flags { {k: int(v) for k, v in allm.flag.value_counts().items()} } | speakers {allm.speaker.nunique()}")
    print(f"ratio median {allm.ratio.median():.2f}  p5 {allm.ratio.quantile(.05):.2f}  p95 {allm.ratio.quantile(.95):.2f}")
    print("=========================================================")


if __name__ == "__main__":
    main()
