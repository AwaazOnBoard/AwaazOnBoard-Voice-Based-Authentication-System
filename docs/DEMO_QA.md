# Demo Q&A (deepfake detector)

Questions an examiner may ask, with answers backed by our logged results (`docs/DEEPFAKE_TRACKER.md` §11).
Add new entries at the bottom.

---

## Q1. Does the fine-tuned model work on both old narrowband phone audio (2G/2.5G) and clean modern phone audio?
*Asked 2026-11-27.*

**Short answer:** yes for both. It works best on modern wideband/clean audio and well, but less well, on
narrowband phone audio.

| Kind of call | Closest test condition we ran | Error (EER) before → after fine-tuning |
|---|---|---|
| Modern phone / HD Voice / VoLTE / app call (wideband, up to ~7 kHz) | **E1** clean, band-limited to 7 kHz | 10.9 % → **3.2 %** |
| Old 2G/2.5G / landline (narrowband, 300–3400 Hz, 8 kHz) | **E2** telephony: 8 kHz, 300–3400 Hz band-pass, noise at 15 dB SNR | 26.0 % → **10.7 %** |
| Narrowband + compressed browser/VoIP stream | **E3** = E2 + Opus 16 kbps | 33.0 % → **13.0 %** |

Why narrowband is harder: the 2G band throws away everything above 3.4 kHz, which is where many synthesis
artefacts live, so the detector has less evidence. Fine-tuning with phone-line and codec augmentation cut the
narrowband error by about 60 %, and the gap between clean and narrowband shrank from 22 points to about 10.

**Honest limits (say these if asked):**
- E2/E3 are *simulated* phone channels (band-pass + noise, Opus). We did **not** simulate the real 2G voice codecs
  (GSM-FR / AMR-NB) or the VoLTE codec (AMR-WB/EVS). Real 2.5G calls also have codec artefacts and packet loss, so
  expect real-call error at or above the E2 number.
- The simulated channels resemble the training augmentation, so they are partly "seen" conditions. The
  independent real-world check is a set of clones recorded through the app (EVAL-EL, not yet built).
- At one fixed threshold, narrowband audio makes real voices score lower (more genuine users rejected), so the
  production threshold must be calibrated on the real call/app channel.
- Possible extension: add an extra eval condition with a real AMR-NB codec round trip (as a new, separately named set,
  never by changing the frozen sets).

---

## Q2. What if we retrain on real 2G phone audio? Would it improve 2G and keep the clean 3.2 %? Or should we run two models?
*Asked 2026-11-27. Reconstructed 2026-11-30 from the question (the original chat answer was not saved verbatim). These are reasoned expectations, **not measurements**: no real-2G run exists yet, so no numbers are quoted.*

**Short answer:** retraining on real 2G audio should help real 2G calls, and a single model can very likely keep its clean
performance if the training mix still contains clean and wideband audio. This has to be verified, not assumed. Two separate
models are a possible later comparison, not the first thing to build.

**What we expect, and why**
- *Better on real 2G:* today's narrowband numbers (E2 10.7 %, E3 13.0 %) come from **simulated** channels (band-pass + noise, Opus).
  Real 2G adds codec artefacts (GSM-FR / AMR-NB) and packet loss that the model has never seen. Training on them (or on our data passed
  through those codecs) should reduce real-call error. The gain shows on a real-codec test set (the proposed E4), not necessarily on E2/E3.
- *Clean performance:* the risk is forgetting. ft1 already trains on a mix (clean, noise, telephony, Opus, same probabilities for real and fake),
  and that is why clean stayed at 3.2 % while narrowband improved. A new run would keep that mix and add real-codec samples, never train on narrowband only.
  We would keep the new model only if clean EER stays within the normal spread (5 eval speakers means several points of noise) on the same frozen sets.
- *Cheapest route to "real 2G" data:* push the existing LUMS clips through real codecs (e.g. AMR-NB / GSM via ffmpeg, if the codec is available; to be checked)
  instead of recording phone calls. Recorded real calls would be better but are slower, costlier and raise consent questions.

**Two models (clean/wideband model + narrowband model)?**
- Pros: each can specialise.
- Cons: two 340 M-parameter models = about double the memory and CPU time; needs a channel detector (bandwidth / codec) that can be wrong, and a wrong pick
  applies the wrong model; twice the maintenance and evaluation. Our single mixed-training model already shrank the clean-vs-narrowband gap from 22 to about 10 points.
- Suggested order: (1) build E4 (real codec round trip, new named set) and measure ft1 on it; (2) only if E4 is clearly worse than E2, train `ft2` (mixed, plus codec data);
  (3) a two-model setup only as a labelled comparison.

**Honest limits to state:** no real-call data was measured; E4 and `ft2` do not exist yet; the production threshold still needs calibration on the real channel.

---

## Q3. Does the detector stop modern AI voice clones (e.g. zero-shot cloning tools)?
**Short answer: not yet, and we measured it.** On our frozen test of 206 real and 206 clone clips (OmniVoice clones of Common Voice Urdu speakers, 18 unseen speakers) the fine-tuned detector's error rate was about 27 % on clean audio and about 45 % on phone-quality audio (50 % is a coin flip). On the older LUMS Urdu fakes it scores 3 % / 11 % / 13 %.
- **Why:** it was trained on two older speech generators. A newer generator leaves different traces, and the phone channel removes the rest. This is a known problem in the field (poor transfer between generators).
- **Why not just move the threshold:** when the two groups of scores overlap almost completely, no threshold separates them. We tested on a separate calibration set and saw the same.
- **What the project still has against cloning:** the Gatekeeper, the random 3-digit liveness challenge (the attacker must generate speech live) and the ECAPA identity check. The detector is an extra layer with stated limits.
- **What we would do next:** train on clones from a modern generator with new speakers and test on a second, different generator.
**Honest limits:** one clone generator, 18 test speakers, simulated phone channels, margin of error about ±4–5 points.


## Q4. Is the detector actually running in the system, and why doesn't it block anything?

**Short answer:** yes. The second model (ft2) runs in the live service after the Gatekeeper, for both the login check and every banking command. By default it is in **monitor mode**: it scores every attempt, saves the score, and shows it in the console's forensic panel, but it does not change the decision.

- **Why not block:** at the threshold chosen on the development set, ft2 rejects about 24 % of real Common Voice clips on telephone audio. Blocking with that threshold would lock out many real customers. The threshold must first be calibrated on the separate calibration set (CAL-OSC) and then checked on real recordings collected in monitor mode.
- **Can it block?** Yes: setting `AWAAZ_SPOOF_MODE=enforce` makes a low score reject the attempt with "Deepfake Suspected", before the digit challenge and voice match run.
- **Why after the Gatekeeper:** the detector scores silence and plain noise as "real", so the Gatekeeper's no-speech check must come first.
- **Cost:** on a 2-core test CPU, about 0.7 s per attempt, about 5 s to load at startup, about 2.4 GB of memory at peak. Only one 4-second window is scored, so long recordings cost the same.
- **Safety of the integration:** if the model file is missing, the detector switches itself off and the system runs exactly as before.
