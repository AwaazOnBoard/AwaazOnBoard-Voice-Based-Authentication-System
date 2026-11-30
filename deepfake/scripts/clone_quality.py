"""Is a clone generator a REALISTIC attack, or just junk that any detector catches?  (run in a scratch Colab notebook, GPU)

For a sample of clones it measures, next to the paired REAL clip as the ceiling:
  * speaker similarity: cosine (base public ECAPA) between the clone and the speaker's centroid built from OTHER real clips;
  * intelligibility: Whisper-small Urdu transcript vs the sentence (difflib ratio, 0..1).
Provisional gate for accepting a second generator as a realistic attack: clone median speaker-similarity >= 0.40 AND intelligibility
median >= 0.6 x the real clips' median. The decision is made by comparing OmniVoice and XTTS side by side (same script, same speakers):
a generator much worse than OmniVoice on both numbers is not used as the "unseen modern clone" exam.

  python deepfake/scripts/clone_quality.py --clones-dir clones_mp3 --manifest clones_manifest.csv --n 40            # OmniVoice
  python deepfake/scripts/clone_quality.py --clones-dir clones_xtts_mp3 --manifest clones_xtts_manifest.csv --n 40  # XTTS
Needs: pip install openai-whisper  (+ speechbrain, as in osc2_select.py)
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from deepfake.common import DRIVE  # noqa: E402
from deepfake.scripts.osc2_select import decode16k, load_ecapa  # noqa: E402


def norm(t: str) -> str:
    return re.sub(r"[\s​‌‍؟۔،.,!?;:\"'()\-]+", "", str(t)).lower()


def main() -> None:
    import numpy as np
    import pandas as pd
    import torch
    import whisper
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=str(DRIVE / "osc_src"))
    ap.add_argument("--clones-dir", default="clones_mp3")
    ap.add_argument("--manifest", default="clones_manifest.csv")
    ap.add_argument("--n", type=int, default=40)
    a = ap.parse_args()
    src = Path(a.src)
    m = pd.read_csv(src / a.manifest)
    m = m[m.flag == "OK"]
    m = m.groupby("speaker").head(2).sample(frac=1, random_state=1234).head(a.n)          # spread over speakers
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    embed = load_ecapa(dev)
    asr = whisper.load_model("small", device=dev)

    def transcribe(x):
        return asr.transcribe(x.astype("float32"), language="ur", fp16=dev == "cuda", temperature=0.0)["text"]

    centroid = {}
    rows = []
    for r in m.itertuples():
        spk_dir = src / "speakers" / r.speaker
        if r.speaker not in centroid:
            others = [f for f in sorted(spk_dir.glob("*.mp3")) if f.name != r.real_file][:12]
            E = np.stack([embed(decode16k(f)) for f in others])
            c = E.mean(0)
            centroid[r.speaker] = c / (np.linalg.norm(c) + 1e-9)
        xc, xr = decode16k(src / a.clones_dir / f"{r.clone_id}.mp3"), decode16k(spk_dir / r.real_file)
        rows.append({"cos_clone": float(embed(xc) @ centroid[r.speaker]), "cos_real": float(embed(xr) @ centroid[r.speaker]),
                     "asr_clone": difflib.SequenceMatcher(None, norm(transcribe(xc)), norm(r.sentence)).ratio(),
                     "asr_real": difflib.SequenceMatcher(None, norm(transcribe(xr)), norm(r.sentence)).ratio()})
    d = pd.DataFrame(rows)
    print("\n========= PASTE EVERYTHING BELOW BACK TO CLAUDE =========")
    print(f"generator folder: {a.clones_dir} | clips: {len(d)} | speakers: {m.speaker.nunique()}")
    print(f"speaker similarity (ECAPA cos to speaker centroid): clone median {d.cos_clone.median():.3f} | real median {d.cos_real.median():.3f}")
    print(f"intelligibility (Whisper-small vs sentence, 0..1): clone median {d.asr_clone.median():.3f} | real median {d.asr_real.median():.3f}")
    print(f"clone/real intelligibility ratio: {d.asr_clone.median() / max(1e-9, d.asr_real.median()):.2f}")
    print(f"GATE (cos_clone >= 0.40 and ratio >= 0.60): {'PASS' if d.cos_clone.median() >= 0.40 and d.asr_clone.median() >= 0.6 * d.asr_real.median() else 'FAIL'}")
    print("=========================================================")


if __name__ == "__main__":
    main()
