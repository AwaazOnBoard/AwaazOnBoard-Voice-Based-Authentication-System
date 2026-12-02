# Report Notes: deepfake / anti-spoofing defense (everything needed to write the FYP chapter)

Purpose: one place that keeps **all facts, numbers, decisions, reasons, problems and fixes** of the deepfake work, so
nothing is lost when the report is written. Written 2026-11-30 from the full working history.
Source-of-truth files stay `docs/DEEPFAKE_TRACKER.md` (status, specs, run log), `docs/PROGRESS.md` (decisions),
`docs/DEMO_QA.md` (examiner Q&A). This file is the narrative + numbers digest; if it disagrees with the tracker, the tracker wins.
Use simple language in the report; the user (Haseeb) prefers plain explanations.

---

## 1. Problem and where the detector sits
- Awaaz verifies Urdu callers over telephony-quality audio: Gatekeeper (no-speech / multi-speaker) → Whisper digit liveness → ECAPA speaker match.
- **Gap:** a voice clone (TTS/VC deepfake) can sound like the enrolled person and pass ECAPA (it only checks "same voice"). The digit challenge helps only against replay of fixed recordings, not live cloned speech.
- **Goal:** add a spoof detector: `Gatekeeper → Spoof detector → Liveness → ECAPA` (also on `/authenticate/continuous` for bank commands).
- Success criteria (tracker §1): G1 fine-tuned EER clearly below zero-shot; G2 detector catches clones that ECAPA alone accepts; G3 few real users wrongly rejected; G4 integrated with CPU latency ≤ 3 s.
- Reference: the LUMS paper's own detectors were at chance on this data (AASIST-L EER 0.495 VITS / 0.524 Tacotron).
- Important constraint: the detector scores **silence/noise as "real"** (+10.5 log-odds), so it must run after the Gatekeeper's no-speech check.

## 2. Timeline (what happened, in order)
| Date | Event |
|---|---|
| 2026-11-16 | Final phase chosen: deepfake defense (not the bank agent). Budget ~10–14 part-time days. Shortlist XLSR-SLS (primary), AASIST (light fallback), Nes2Net-X. Docs CLAUDE/ARCHITECTURE/PROGRESS created. |
| 2026-11-21 | Model chosen: XLSR-SLS (fine-tune on LUMS Urdu + channel augmentation; clones as held-out test). |
| 2026-11-22 | Tracker + Colab-first workflow; P1 download LUMS; P2 split frozen; shortcut + duplicates found; D8 fix; P2.2 build; P3 port + parity + baseline eval. |
| 2026-11-23 | P5 smoke test; ft1 trained (account switch mid-run); P6 ft1 evaluated (one pass). All three Google accounts have 5 TB. |
| 2026-11-24 | Side task: get the OLD (no deepfake) project running for a demo (lost Docker Postgres, broken venv). |
| 2026-11-27 | Own recordings (P4) dropped by user; open-source clone set proposed; DEMO_QA Q1 written (narrowband vs wideband). |
| 2026-11-29 | Common Voice Urdu downloaded via API; 25 speakers chosen and checked; OmniVoice clones made (300); signal check; `build_osc.py` written and tested. |
| 2026-11-30 | `build_osc.py` run on Colab (EVAL-OSC / CAL-OSC built); cheap-feature shortcut probe run on CAL-OSC (result in §9.8). |

## 3. Why XLSR-SLS
- XLS-R 300M (self-supervised on 128 languages, ~436k h) + SLS head (layer-wise sigmoid gates over all 24 transformer layers). Published by Zhang, Wen, Hu, ACM MM 2024, MIT licence; weights HF `SpeechAntiSpoofingBenchmarks/XLSR-SLS`.
- Best open generalisation among candidates; multilingual front-end (includes Urdu-like languages); the LUMS paper showed small CNN/ResNet detectors were at chance on Urdu, so an SSL front-end on Urdu was an open gap.
- Costs/risks: 340.8 M params (1.36 GB fp32), fixed 64,600-sample (4.04 s) window because the head flattens 67×341 features, old fairseq/torch-1.12 upstream stack, telephony false rejects.
- Exact architecture, layer table and sizes: tracker §4. Labels: class 1 = bona fide, 0 = spoof.
- **Score = log-odds = logp[bona] − logp[spoof]** (D9): upstream logp[bona] saturates near −1e-5 in float32 for confident real clips and creates ties that corrupt EER. Accept as bona fide iff score > τ.

## 4. Data
### 4.1 LUMS Urdu deepfake dataset (train/dev/eval source)
- HF `CSALT/deepfake_detection_dataset_urdu`, **CC BY-NC 4.0** (academic use only; never redistribute; never commit audio). HF release is a subset of the paper's ~37k utterances: **6,794 files** (Bonafide 3,398; VITS 1,698; Tacotron 1,698), 17 speakers (7 F / 10 M), read speech, quiet room.
- Inventory: all mono PCM_16, 0 unreadable; 16 kHz ×4,996 + 20 kHz ×1,798; median 7.8 s; 246 clips < 4.04 s.
- **Speaker-disjoint split 8/4/5** (frozen 2026-11-22, seed 1234, `deepfake/splits/lums_split.json` sha256 82910e20…): train S04 S05 S06 S07 S08 S11 S13 S15; dev S01 S02 S12 S14; eval S03 S09 S10 S16 S17. A speaker's bona fide + VITS + Tacotron stay in the same split.
- Counts after split: train 1,598 real + 1,596 spoof; dev 800 + 800; eval 1,000 + 1,000. After dedupe and trimming: EVAL 1,995 (1000/995), DEV 1,593 (800/793), TRAIN 3,088 (1499/1589).

### 4.2 Two data problems found and fixed (good report material)
1. **Sample-rate label leak:** Tacotron = 1,698/1,698 at 20 kHz, VITS = 16 kHz, bona fide = 3,298 at 16 kHz + 100 at 20 kHz. A model could classify by file bandwidth. **Fix D8:** low-pass every file at 7 kHz at its native rate, resample to 16 kHz, low-pass again at 7 kHz. Check afterwards: energy above 7.2 kHz ≈ 5e-10 for all groups (Tacotron 1.4e-9).
2. **Duplicates:** 198 files shared a sha256 with another file → kept one copy (eval > dev > train), dropped 99, 0 cross-split, 0 label conflicts. 19 short Tacotron clips dropped (<1 s after trim: eval 5, dev 7, train 7).

### 4.3 Preprocessing (same for every source and both classes)
mono → 7 kHz band-limit (native) → resample 16 kHz → 7 kHz band-limit again → trim leading/trailing silence (20 ms frames, keep frames within 40 dB of max, ±5 frames margin) → peak-normalise 0.95 → drop < 1.0 s → store 16-bit PCM WAV in per-set `.tar` on Drive with per-file sha256 manifests.
Short clips are tile-repeated to 64,600 samples at scoring time.

### 4.4 Eval conditions (precomputed once, seed = hash(relpath))
- **E1** clean (after preprocessing; i.e. "clean, 7 kHz band-limited").
- **E2** telephony: 8 kHz, 300 Hz high-pass + 3400 Hz low-pass, white noise SNR 15 dB (same recipe as backend `TelephonySimulator`), peak-normalise, back to 16 kHz.
- **E3** = E2 + WebM/Opus 16 kbps round trip via ffmpeg.
- Frozen manifest hashes: tracker §8.5.

## 5. Evaluation protocol and golden rules
1. Eval set frozen (hash-checked) before any model is scored on it; speaker-disjoint from training.
2. Eval never used for training, threshold, early stopping or hyperparameters. DEV only for those.
3. E2/E3 precomputed once with fixed seeds.
4. Same window/scoring protocol for every model: primary = first 64,600 samples (tile if shorter, = ASVspoof/Arena protocol); secondary = mean over ≤4 non-overlapping windows.
5. A changed frozen set = a new named set. Every run gets one eval pass, logged (tracker §12).
- τ = EER threshold on **DEV E2** only; applied unchanged to every EVAL condition. Metrics: EER, AUC, bona-fide reject rate and spoof accept rate at τ.
- Eval-looking rule (made explicit 2026-11-23): final model chosen by DEV `select` metric, never by EVAL.

## 6. Engineering (what was built and why)
- **HF `transformers` port of XLSR-SLS** (`deepfake/model/xlsr_sls.py`), no fairseq: own 24-block encoder loop collecting raw block outputs (v4 and v5 `hidden_states` differ; LayerDrop/SpecAugment must be impossible because SLS needs all 24 layers). Weight mapping fairseq→HF; 440 tensors, 10 pretraining-only tensors skipped (quantizer, project_q, final_proj, encoder.layer_norm, mask_emb; 1.95 M) → 338.84 M used.
- **Parity vs the published ONNX model** (mandatory): synthetic max |Δlogprob| 3.5e-5 locally; on Colab 23 windows: CPU 3.7e-4, GPU 1.1e-4, same decisions. Every pretrained eval re-scores `parity_ref.npz` (tol 2e-3) to catch library drift. Pinned: HF revision `6b99ebc9…`, MMpaper_model.pth sha256 `0d315184…5fa6` (1,363,354,095 B), ONNX sha256 `0aa36298…1bbd`.
- Exact math for scoring (`set_exact_math`: no TF32, fp32). Training uses fp16 autocast.
- **Colab/Drive operating model:** thin notebook + repo scripts; MASTER SEQUENCE every session; durable data on Drive `MyDrive/AwaazDeepfake`, scratch on `/content/work`; atomic Drive writes (`.partial`→rename); step markers in `state/`; resumable scoring; checkpoint every 15–30 min; account rotation (3 accounts, 5 TB each); Drive-login cell to purge own replaced checkpoints from Trash.
- Training pitfalls checklist (21 items) with guards: tracker §15.
- Local testing: tiny 2-layer model harness on CPU (full model OOMs on the 7 GB sandbox).

## 7. Training (ft1)
- Init from pretrained; CNN feature encoder frozen; AdamW lr 3e-6 backbone / 3e-5 head, wd 1e-4, 100 warm-up steps; fp16 + GradScaler; batch 8 × accum 2 = 16; clip 1.0; weighted NLL (inverse class frequency); crop = random 64,600 window.
- **Label-blind augmentation, same probability for both classes:** noise 0.3 (SNR 15–40), impulses 0.1, telephony 0.5 (8 kHz, HP 200–400, LP 3000–3600, SNR 10–30), Opus 0.3 (12/16/24/32 kbps), random peak gain 0.3–0.95. Reason: baseline showed channel is the main failure; label-blind aug stops "phone-sounding = fake".
- Selection/early stop (D10): mean EER of DEV E1 and DEV E2; patience 3; max 10 epochs. Deterministic per-sample RNG (seed, epoch, index) → exact mid-epoch resume; config-hash guard.
- Run: 10 epochs, 1,925 optimiser steps, ~9 clips/s on T4, GPU peak 9.1 GB, ~7 min train + ~1 min DEV per epoch; resumed once (account switch at epoch 4); checkpoint saves 127–209 s. **Best epoch 7** (DEV E1 9.86 / E2 17.14, select 13.50).
- DEV curve (E1 / E2 EER %): ep1 20.53/24.61, ep2 16.26/22.35, ep3 14.25/22.47, ep4 13.12/22.10, ep5 14.88/23.23, ep6 11.49/20.03, **ep7 9.86/17.14**, ep8 10.99/19.15, ep9 10.73/20.03, ep10 9.86/17.89. Epoch 1 is worse than baseline on E1 (head re-calibrates first); noise ±2–3 pts (DEV has only 4 speakers).
- Checkpoints on Drive: `checkpoints/ft1/ft1_best.pt` (fp16), `ft1_last.pt`; results `results/baseline`, `results/ft1`.

## 8. Results on frozen EVAL-LUMS (primary window)
| | E1 clean | E2 telephony | E3 tel+Opus |
|---|---|---|---|
| Baseline EER % | 10.88 | 26.02 | 32.98 |
| **ft1 EER %** | **3.21** | **10.68** | **12.98** |
| Relative cut | −70 % | −59 % | −61 % |
| AUC baseline → ft1 | 0.955 → 0.995 | 0.822 → 0.960 | 0.746 → 0.948 |
| VITS ft1 (baseline) | 4.60 (15.80) | 14.60 (32.40) | 17.20 (36.00) |
| Tacotron ft1 (baseline) | 0.80 (2.41) | 4.07 (20.20) | 5.68 (30.30) |
- At τ_dev: ft1 bona-fide reject / spoof accept: E1 0.1 % / 21.8 %, E2 9.1 % / 12.8 %, E3 23.0 % / 6.1 % (baseline E1 1.0/29.8, E2 17.9/32.9, E3 56.0/13.6). τ_baseline = −12.48, τ_ft1 = +1.10 (log-odds).
- Multi-window scoring (secondary): baseline 8.12/26.32/33.08; ft1 2.71/11.78/12.98. No consistent gain on channel conditions → deployment uses the primary (first-window) score (cheaper).
- DEV vs EVAL: ft1 DEV 9.86/17.14 vs EVAL 3.21/10.68. EVAL is easier (speaker difficulty, not leakage: eval never used for any decision). With 4–5 speakers per set, expect several points of spread; report both.
- Baseline reading: strong zero-shot on clean Urdu, collapses on telephony; telephony/Opus push **real** speech toward "fake" (E3 bona-fide median −13.1 vs spoof −15.4).
- **One threshold does not fit all channels:** ft1 bona-fide medians 9.6 → 4.9 → 3.4 for E1/E2/E3; the dev-E2 τ is too lenient on clean and too strict on E3. EER (threshold-free) is the fair before/after number; deployment τ must be calibrated on in-domain data.
- Report caveats: simulated channels (E2/E3 close to the training augmentation, partly "seen"); old-style TTS (VITS/Tacotron); small number of speakers; HF release is a subset of the paper's data.

## 9. Open-source clone set (EVAL-OSC / CAL-OSC): replaces the ElevenLabs / own-recordings plan
### 9.1 Why it changed
Own-voice recordings and an ElevenLabs set were planned (EVAL-EL). The user declined to record or gather it; the supervisor approved using openly licensed audio. Modern clones are a better test than 2019-style TTS, and the plan needed realistic clone attacks.
### 9.2 Ethics and licence (state in the report)
- Real voices: Mozilla Common Voice Urdu 27.0 (**CC0-1.0**, volunteers contribute for open use). A CC0 licence is not a specific consent to be cloned.
- **ElevenLabs was not used** for third-party voices: its policy requires the rights/consent of the person cloned; the supervisor's approval covers the research plan, not the speaker's or the vendor's consent. Clones made with **OmniVoice** (Apache-2.0; its model card prohibits unauthorised cloning/impersonation, so use is a defensive detector test only).
- Rules: research/defence use only; clones stay on Drive, never published; no attempt to identify speakers (client_id is an anonymous hash, folders renamed spk01–25); delete clones and audio after the FYP; cite both licences; share only with supervisor/examiners.
- XTTS-v2 does not officially support Urdu (a community Urdu fine-tune exists) and was dropped as main generator.
- FLEURS `ur_pk` (CC-BY-4.0) was considered; dropped because it has **no speaker IDs** (only gender), so "25 speakers" could not be selected directly (an ECAPA-clustering workaround was proposed, then Common Voice used).
### 9.3 Source data and access
- Dataset "Common Voice Scripted Speech 27.0 – Urdu", MP3, ~5.79 GB (`cv-corpus-27.0-2026-09-11/ur`), obtained from Mozilla Data Collective (since Oct 2025 CV is served there) with an **API key** (POST `/api/datasets/<id>/download` → presigned URL), downloaded directly into Drive from Colab so nothing touched the laptop. The API key was pasted in chat once → **revoke it on the Mozilla site and delete the Colab secret.**
- `validated.tsv`: 67,940 rows; columns client_id, path, sentence_id, sentence, sentence_domain, up_votes, down_votes, age, gender, accents, variant, locale, segment. Filter up_votes ≥ 2 and down_votes = 0 and file exists → **57,709 clips, 415 speakers**; **285 speakers with ≥ 15 clips** (gender 167 male_masculine, 74 female_feminine, 44 unknown).
### 9.4 Speaker selection
- 25 speakers: up to 10 female by clip count, then next-best speakers → 10 F / 13 M / 2 unknown. Up to 40 clips each copied (1,000 clips, 23 MB) to Drive `FYP_OSC_data/speakers/spkNN` + `manifest.csv`.
- **Single-speaker check** with base public ECAPA (speechbrain/spkrec-ecapa-voxceleb): keep clips 2.5–12 s, non-silent, cosine to speaker centroid ≥ 0.45; speaker OK if ≥ 15 kept and median cosine ≥ 0.55 (guards against a Common Voice client_id covering two people). All 25 passed. Median cosine per speaker (clips kept): spk01 .858 (27), 02 .811 (32), 03 .832 (40), 04 .797 (32), 05 .779 (28), 06 .844 (40), 07 .846 (36), 08 .737 (23), 09 .754 (34), 10 .686 (34), 11 .820 (36), 12 .739 (29), 13 .842 (37), 14 .664 (25), 15 .798 (38), 16 .593 (39), 17 .717 (33), 18 .622 (34), 19 .795 (33), 20 .761 (35), 21 .814 (35), 22 .764 (35), 23 .727 (35), 24 .776 (35), 25 .800 (35). Weakest: spk16 (.593), spk18 (.622), spk14 (.664).
- `selection.csv`: 3 reference clips per speaker (cleanest, ≥ 3 s) = 75 refs; 765 "real" clips; never mix refs into scoring.
### 9.5 Clone generation (OmniVoice)
- Model `k2-fsa/OmniVoice` (pip `omnivoice`), T4, fp16. Call `model.generate(text, ref_audio, ref_text)`; ref = one of the speaker's 3 reference clips (rotated; converted to 16 kHz wav; its own transcript passed as ref_text); output 24 kHz; generate() returns numpy in this version. Seed 1234 + spk×100 + k.
- Each speaker: first 12 real clips (sorted by filename) define the sentences; the clone says the **same sentence** as its paired real clip (no text shortcut). 300 clones, **2.3 s per clip**, 287 OK, **13 LENGTH_ODD** (clone length outside 0.5–1.6× the real clip). Per-gender counts 120 F / 156 M / 24 unknown.
- Mini listening test (user, 3 speakers incl. the weakest-cosine one): voices "almost identical" to the real ones. (Assistant cannot listen to audio.)
- Output: `clones_raw/*.wav` (24 kHz), `clones_mp3/*.mp3` (**MP3 32 kHz mono 48 kbps** = Common Voice format), `clones_manifest.csv`.
### 9.6 Signal comparison real vs raw clone (9 pairs, 3 speakers; before the MP3 round trip)
| Property | Real (CV MP3) | Clone | Consequence |
|---|---|---|---|
| Format | MP3 32 kHz, 48 kbps | WAV 24 kHz | format giveaway → MP3 round trip |
| Edge silence | 0.5–0.8 s (up to 2.2 s) | 0.12–0.2 s | trimmed by preprocessing |
| Content > 8 kHz | little (cut-off ~6.7–7.7 kHz) | up to 10–11 kHz | removed by 7 kHz band-limit |
| Digital silence (exact zeros) | none | 3 of 9 clones | MP3 round trip |
| Length (same sentence) | longer | ~15–25 % shorter raw | after trim: real 3.57 s vs fake 3.16 s on the built sets (−11 %) |
Possible extra asymmetry (hypothesis, unverified): Common Voice audio is probably recorded in the browser with a lossy codec and then converted to MP3, i.e. real = double-compressed, clone = single MP3.
### 9.7 Build (`deepfake/scripts/build_osc.py`, run 2026-11-30)
- Pre-declared rules (before any scoring): LENGTH_ODD clones dropped **together with their paired real clip** (13 pairs → 287 pairs kept); CAL-OSC = 7 speakers (3 F + 3 M + 1, sha256 order, seed 1234: spk03 spk09 spk10 spk14 spk15 spk19 spk21; 3 F + 4 M); EVAL-OSC = the other 18 (9 M, 7 F, 2 unknown). EVAL-OSC scored once per model; CAL-OSC may calibrate a per-channel threshold. Same preprocessing code as LUMS (imported from `build_eval.py`). No clip dropped after trimming.
- Output: **EVAL-OSC 412 files (206 real / 206 fake, 23.8 min)** for e1/e2/e3; **CAL-OSC 162 files (81/81, 8.9 min)**. Manifest sha256: evalosc e1 `1d6fb463…48e8`, e2 `8dacfb5b…050a`, e3 `63e4685b…10d6`; calosc e1 `2c3880c5…b6d5`, e2 `3dafa0f4…7c26`, e3 `7e7324bd…c9d5`. (Full hashes: tracker §8.5; added to `frozen_hashes.json` 2026-11-30.)
- Leak check E1 (120 files per label): energy above 7.2 kHz real 3.3e-9 vs fake 9.0e-10 (3.7×); mean length 3.57 s vs 3.16 s. In float (no 16-bit rounding) my 9-pair sample gave 1.5e-11 vs 2.3e-12: much of the printed value is the 16-bit storage floor, but real stays higher.
### 9.8 Cheap-feature shortcut probe (CAL-OSC only, leave-speaker-out logistic regression, 11 simple features, 162 clips, noise about ±0.05–0.07)
| Condition | All cheap features together (AUC) |
|---|---|
| E1 clean | **0.723** |
| E2 telephony | 0.578 |
| E3 tel+Opus | 0.589 |
E1 single-feature AUC (>0.5 = higher in real): log_hf_energy 0.751, band_6-7k 0.651, crest 0.638, duration 0.593, floor_p10 0.590, frac_quiet 0.572, band_3-4k 0.559, band_4-5k 0.521, band_5-6k 0.498, floor_p25 0.376 (i.e. 0.624 lower in real), rms_db 0.362 (0.638 lower in real).
Reading: on clean audio there is a mild cheap cue (mostly high-frequency residual near the 7 kHz cut and level/crest differences, which are linked: peak-normalised real speech has more peaks, lower RMS, so the 16-bit floor is relatively higher). Some of it may be a genuine clone artefact (TTS under-generates fine high-frequency detail), which is a legitimate cue, not a dataset flaw. After the 3.4 kHz telephony band-limit the cue is gone (0.58–0.59 ≈ chance for n = 162). Pre-stated rule was "≥ 0.7 → consider rebuilding"; E1 is just over, E2/E3 are under.
**Decision (taken 2026-11-30, user proceeded to scoring): frozen as built; treat **E2/E3 (telephony) as the headline OSC result** (our use case), report E1 with this caveat; do not rebuild repeatedly (forking paths). Alternative if the user prefers: rebuild once storing float32 WAVs (removes the 16-bit floor), re-run the probe, then freeze.

## 9.9 Result of scoring on EVAL-OSC (2026-11-30): negative, important finding
One scoring pass per model, sets frozen first (hashes in tracker §8.5). EVAL-OSC EER %, E1 / E2 / E3: baseline 30.10 / 45.63 / 41.75; ft1 27.18 / 45.15 / 43.69 (AUC 0.782 / 0.591 / 0.595). On EVAL-LUMS the same ft1 gets 3.21 / 10.68 / 12.98. CAL-OSC (other speakers): ft1 38.3 / 45.7 / 48.2 (AUC 0.65 / 0.54 / 0.51). At the dev threshold ft1 accepts 66.5 % of clean clones (E1) or rejects 54 % / 68 % of real callers (E2 / E3). Chance level is 50 % EER. Interpretation: the fine-tuned detector learned the two LUMS generators and the LUMS conditions and does not carry over to a modern zero-shot cloner; telephony removes what little signal remains. A second bona-fide-side shift exists (Common Voice real clips score lower than LUMS real clips). Threshold calibration cannot help at AUC about 0.55. Detector AUC on clean audio (0.78) is close to the cheap-feature probe (0.72), so clean-audio separation may be partly artefacts. Use this as the report's cross-generator generalisation result and limitation; state clearly that ft1 is validated only against LUMS-type attacks. CI about ±4–5 EER points at n = 206 (does not change the conclusion at telephony). Possible next step (D11): ft2 with clone training data from new Common Voice speakers plus a second generator for evaluation.

## 10. Limitations and threats to validity (for the report)
- Simulated, not real, telephony (no GSM-FR / AMR-NB / AMR-WB / EVS codec, no packet loss). Real-call error is expected to be at or above the E2 number. Optional new set E4 with a real AMR-NB codec round trip (a **new** named set; never change frozen sets).
- Old-style TTS in LUMS (VITS, Tacotron); modern zero-shot clones tested only through EVAL-OSC (one generator, OmniVoice, one model family; other generators untested).
- Few speakers (5 LUMS eval; 18 OSC eval) → wide confidence intervals; EVAL easier than DEV by ~6 EER points.
- Common Voice clips are short (~3.5 s), crowd-recorded, noisy; ft1 was trained on long, quiet, studio-like LUMS speech → domain shift will hurt real-user reject rate. Clips shorter than 4.04 s are tile-repeated.
- Threshold: single τ does not fit all channels; needs calibration on the real call channel (CAL-OSC is a first step).
- Compute: 340.8 M parameters, CPU latency in the backend not yet measured (target ≤ 3 s).
- Replay attacks, adversarially noise-added clones, and unseen generators are out of scope so far.
- An attacker could add noise to a clone; the clean-vs-clone cue may shrink (E2/E3 results are the more robust evidence).

## 11. Not done yet / next steps
1. DONE: OSC hashes frozen. 2. DONE: baseline_osc and ft1_osc scored once (§9.9). 3. CAL-OSC threshold: not useful at AUC about 0.55.
3b. D11 DECIDED 2026-11-30: try `ft2` (from pretrained; new Common Voice speakers, real + OmniVoice clones; tested on EVAL-LUMS, EVAL-OSC and, if the quality gate passes, an XTTS-clone set). Pass/fail rules R1–R3 were written before any ft2 number (tracker §16). If it fails, the ft1 negative result is the report's generalisation finding.
4. System-level demo: enrol a Common Voice speaker in Awaaz with real clips, attack with their clone → ECAPA alone accepts vs ECAPA + detector blocks (ECAPA used is the fine-tuned Awaaz model, threshold 0.2393).
5. P7 backend integration (`backend/src/verification/spoof_detector.py`, after Gatekeeper, AuthLog reason, forensics UI, Docker prefetch, CPU latency check; fp16/int8 or AASIST fallback if too slow).
6. P8 report + demo. Optional: `ft2` only if E4/OSC shows a clear need; two-model (clean vs narrowband) option only as a comparison; add DEMO_QA entries; revoke Mozilla API key.

## 12. Report skeleton (suggested)
1. Problem and threat model (clone passes ECAPA). 2. Related work (ASVspoof, LUMS Urdu dataset paper, XLSR-SLS, AASIST). 3. Method (XLSR-SLS, HF port, parity, log-odds score). 4. Data (LUMS, preprocessing, leak found and fixed, conditions E1–E3, speaker-disjoint split). 5. Training recipe and augmentation. 6. Results (tables in §8, curve, per-attack, threshold problem). 7. Open-source clone test (Common Voice + OmniVoice; ethics; probe; results when scored). 8. System demo and integration. 9. Limitations. 10. Conclusion.
Figures/tables worth including: baseline vs ft1 EER table; DEV training curve; score distributions (percentiles by label/condition from `evaluate.py`); leak before/after (energy > 7.2 kHz); real-vs-clone signal table (§9.6); probe table (§9.8); pipeline diagram (Gatekeeper → Spoof → Liveness → ECAPA).

## 13. Reproducibility
- Repo `Haseeb-Sultan-NU/AwaazOnBoard-Voice-Based-Authentication-System`, branch `feature/deepfake-defense` (commits: baseline eval e9072ad; ft1 train 6e2d591; ft1 eval 0cc7985; OSC build efcc468). Seed 1234. torch 2.14.1+cu130, transformers 5.22.1 on Colab (baseline run); T4 GPU.
- Run order: MASTER SEQUENCE → P1.1 download_lums → P1.2 inventory → P2.1 apply_split → P2.2 build_eval → P3.1 download_pretrained → P3.2 parity_check → P3.3 evaluate baseline → P5.0 train --smoke → P5.1 train --run ft1 → P6 evaluate ft1 → P4 (OSC): copy `FYP_OSC_data/{speakers,clones_mp3,clones_manifest.csv}` to `AwaazDeepfake/osc_src` → `build_osc.py` → probe → scoring.
- Scratch Colab notebook (not in repo) did: Common Voice download (Cell 1), speaker selection (Cell 2), ECAPA single-speaker check + `selection.csv` (Cell 3), clone test (Cell 4), clone pack zip (Cell 5), full clone generation (Cell 6). Their logic is described in §9.3–9.5; if needed they can be re-created from this description.

## 14. Side note: old-project demo environment (not deepfake, but needed for the demo)
- Lost Docker Postgres: `postgres:15` container user admin / password secret / db awaazonboard; backend `DATABASE_URL` default `postgresql://admin:secret@localhost:5432/awaazonboard` (use 127.0.0.1 if auth confusion); `backend/.env` must not point at user "postgres". If Postgres is unreachable the API silently falls back to in-memory SQLite (then /login and /signup return 503).
- Python venv rebuild: torch/torchaudio **2.1.0+cpu** + pinned requirements (pyannote 3.1.1 needs `torchaudio.set_audio_backend`, missing in newer torchaudio). Git Bash venv activation breaks with spaces in the path (use PowerShell or call the venv python directly). Start from `backend/`: `python -m uvicorn main:app --reload --port 8000`; bank backend `bank_main:app --port 8001`; frontends 3000/3001. Re-enrol voices (voiceprints live in `data/enrollments/`); bank seed account CNIC 1111111111111; admin `0000000000000` / `admin123`.
- Status at the time of writing: user was still installing requirements; outcome not reported.

## 15. Where the other conversation answers live
- DEMO_QA Q1 (narrowband vs wideband) is in `docs/DEMO_QA.md`.
- Chat-only (not logged elsewhere): discussion of retraining on real 2G audio and a two-model (clean + narrowband) alternative on 2026-11-27. Treat any expected numbers from it as planning estimates, not measurements. Add them to DEMO_QA if the examiner topic comes up.

## 16. ft2 results (scored once, 2026-12-02)
- EVAL-OSC (modern OmniVoice clones): EER E1 / E2 / E3 = 4.37 / 19.42 / 17.96 % (AUC 0.989 / 0.905 / 0.908); ft1 was 27.18 / 45.15 / 43.69 % (AUC 0.78 / 0.59 / 0.60). R2 passes.
- EVAL-LUMS: 10.03 / 11.58 / 10.98 % (ft1 3.21 / 10.68 / 12.98). R1 fails on clean (E1) only; the loss is on VITS (13.6 % vs Tacotron 0.6 %). Telephony conditions are equal or better than ft1.
- R3 (XTTS unseen generator) not done: free Colab GPU quota ran out. State it as not done.
- Story for the chapter: adding modern-clone training data fixed the generalisation failure on telephony audio (45 % -> 19 % EER) at the cost of clean-condition VITS accuracy; deployment choice and threshold calibration are still open. Full table in DEEPFAKE_TRACKER §16.
- The main FYP-II report (`report/`, Development template) was written WITHOUT any deepfake content, per the user's instruction; the deepfake chapter (`docs/REPORT_CHAPTER_DRAFT.md`) is added later.
