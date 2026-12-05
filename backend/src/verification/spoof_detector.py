"""Deepfake (synthetic-speech) detector stage: XLSR-SLS fine-tuned for Urdu (see docs/DEEPFAKE_TRACKER.md).

Runs AFTER the Gatekeeper (the detector scores silence/noise as "real", so the no-speech check must come first).

Modes (env AWAAZ_SPOOF_MODE):
  off      - never loaded, never run.
  monitor  - (default) score every attempt, return + log the score, NEVER change the decision.
  enforce  - a score below the threshold rejects the attempt ("Deepfake Suspected").

Score = log-odds  log p(real) - log p(fake); accepted as real iff score > threshold.
Preprocessing = exactly the frozen-eval recipe used to measure the model: 16 kHz mono -> 7 kHz low-pass
-> trim leading/trailing silence -> peak-normalise 0.95 -> first 64,600 samples (tiled if shorter).

If the checkpoint or `transformers` is missing, the detector disables itself and the API keeps working.
"""
from __future__ import annotations

import os
import time

import numpy as np
import torch

SR = 16000
PEAK = 0.95
BANDLIMIT_HZ = 7000.0
DEFAULT_CKPT = "models/deepfake_xlsr_sls_ft2.pt"
DEFAULT_THRESHOLD = -0.8783     # ft2 EER threshold on DEV-LUMS E2 (tracker §16); recalibrate on in-domain audio
MODEL_TAG = "xlsr-sls-ft2"


def _bandlimit(x: np.ndarray) -> np.ndarray:
    from scipy.signal import butter, sosfiltfilt
    sos = butter(8, BANDLIMIT_HZ, btype="low", fs=SR, output="sos")
    return sosfiltfilt(sos, x).astype("float32")


def _trim(x: np.ndarray) -> np.ndarray:
    n = int(0.020 * SR)
    k = len(x) // n
    if k < 3:
        return x
    rms = np.sqrt((x[: k * n].reshape(k, n) ** 2).mean(axis=1)) + 1e-8
    db = 20 * np.log10(rms)
    keep = np.where(db > db.max() - 40.0)[0]
    if len(keep) == 0:
        return x
    return x[max(0, keep[0] - 5) * n: min(k, keep[-1] + 6) * n]


def _norm(x: np.ndarray) -> np.ndarray:
    m = float(np.max(np.abs(x))) if len(x) else 0.0
    return (x * (PEAK / m)).astype("float32") if m > 1e-6 else x


def preprocess(wav: np.ndarray, sr: int) -> np.ndarray:
    """Any-rate mono/stereo float waveform -> one fixed 64,600-sample window, as in the frozen evaluation."""
    from src.verification.xlsr_sls import fixed_window
    if wav.ndim > 1:
        wav = wav.mean(axis=1)
    wav = wav.astype("float32")
    if sr != SR:
        from math import gcd
        from scipy.signal import resample_poly
        g = gcd(sr, SR)
        wav = resample_poly(wav, SR // g, sr // g).astype("float32")
    x = _norm(_trim(_bandlimit(wav)))
    return fixed_window(x).astype("float32")


def _load_state(model, path: str) -> None:
    try:
        sd = torch.load(path, map_location="cpu", weights_only=True)
    except Exception:  # noqa: BLE001  (older torch / extra metadata in the file)
        sd = torch.load(path, map_location="cpu", weights_only=False)
    if isinstance(sd, dict) and isinstance(sd.get("model"), dict):
        sd = sd["model"]                                   # our training checkpoints: {"model": ..., meta}
    sd = {(k[7:] if k.startswith("module.") else k): v for k, v in sd.items()}
    if not any(k.startswith("wav2vec2.") for k in sd):     # the released fairseq-format checkpoint
        from src.verification.xlsr_sls import load_pretrained
        load_pretrained(model, path, strict=True)
        return
    # torch weight-norm naming differs between versions (weight_g/weight_v vs parametrizations.weight.original0/1)
    target = model.state_dict()
    pairs = [("encoder.pos_conv_embed.conv.weight_g", "encoder.pos_conv_embed.conv.parametrizations.weight.original0"),
             ("encoder.pos_conv_embed.conv.weight_v", "encoder.pos_conv_embed.conv.parametrizations.weight.original1")]
    for old, new in pairs:
        a, b = "wav2vec2." + old, "wav2vec2." + new
        if a in sd and b in target and b not in sd:
            sd[b] = sd.pop(a)
        elif b in sd and a in target and a not in sd:
            sd[a] = sd.pop(b)
    model.load_state_dict(sd, strict=True)   # copy_ casts fp16 -> fp32 in place (no extra full-size copy)
    del sd


class SpoofDetector:
    def __init__(self, ckpt_path: str | None = None, threshold: float | None = None, mode: str | None = None):
        self.mode = (mode or os.getenv("AWAAZ_SPOOF_MODE", "monitor")).strip().lower()
        self.ckpt_path = ckpt_path or os.getenv("AWAAZ_SPOOF_CKPT", DEFAULT_CKPT)
        self.threshold = float(threshold if threshold is not None
                               else os.getenv("AWAAZ_SPOOF_THRESHOLD", DEFAULT_THRESHOLD))
        self.available = False
        self.model = None
        if self.mode not in ("off", "monitor", "enforce"):
            print(f"⚠️ Deepfake detector: unknown AWAAZ_SPOOF_MODE '{self.mode}', using 'monitor'.")
            self.mode = "monitor"
        if self.mode == "off":
            print("ℹ️ Deepfake detector: off (AWAAZ_SPOOF_MODE=off).")
            return
        if not os.path.exists(self.ckpt_path):
            print(f"⚠️ Deepfake detector disabled: checkpoint not found at {self.ckpt_path}.")
            return
        try:
            from src.verification.xlsr_sls import XLSRSLS
            t0 = time.perf_counter()
            model = XLSRSLS()
            _load_state(model, self.ckpt_path)
            model.eval()
            import gc
            gc.collect()
            self.model = model
            self.available = True
            print(f"✅ Deepfake detector loaded ({MODEL_TAG}, mode={self.mode}, threshold={self.threshold:+.4f}, "
                  f"{time.perf_counter() - t0:.1f} s).")
        except Exception as e:  # noqa: BLE001
            print(f"⚠️ Deepfake detector disabled: could not load model ({type(e).__name__}: {e}).")

    @torch.inference_mode()
    def score_file(self, wav_path: str) -> dict:
        """Returns {available, mode, score, threshold, verdict, blocks, latency_ms}. Never raises."""
        base = {"available": self.available, "mode": self.mode, "model": MODEL_TAG,
                "threshold": self.threshold, "score": None, "verdict": "not_run", "blocks": False, "latency_ms": None}
        if not self.available:
            return base
        t0 = time.perf_counter()
        try:
            import soundfile as sf
            wav, sr = sf.read(wav_path, dtype="float32", always_2d=False)
            x = torch.from_numpy(preprocess(np.asarray(wav), sr)).unsqueeze(0)
            lp = self.model(x)[0]
            score = float(lp[1] - lp[0])
            is_real = score > self.threshold
            base.update(score=round(score, 4), verdict="real" if is_real else "suspected_fake",
                        blocks=(self.mode == "enforce" and not is_real))
        except Exception as e:  # noqa: BLE001
            print(f"[DEEPFAKE] scoring failed: {type(e).__name__}: {e}")
            base.update(verdict="error")
        base["latency_ms"] = int((time.perf_counter() - t0) * 1000)
        return base
