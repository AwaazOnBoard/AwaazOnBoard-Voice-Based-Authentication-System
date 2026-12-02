# Chapter: Deepfake (Voice-Clone) Defence for Awaaz — DRAFT v1 (2026-12-02)

Status: sections marked **[FILL]** wait for the ft2 results (train + one scoring pass). Everything else uses numbers that are already frozen
in `docs/DEEPFAKE_TRACKER.md` §11. Written in plain language on purpose.

## 1. Problem
Awaaz checks three things: that one person is speaking (Gatekeeper), that the speaker can say a random digit challenge (Liveness), and that the
voice matches the enrolled voiceprint (ECAPA). None of these asks "is this a real human voice?". A cloned voice can say any digits and can sound
like the enrolled person, so it can pass all three. We therefore add a spoof detector between the Gatekeeper and Liveness:
`Gatekeeper → Spoof detector → Liveness → ECAPA`. It must work on telephone-quality audio, because that is Awaaz's use case.

## 2. Method
- **Model:** XLSR-SLS (Zhang et al., ACM MM 2024): the XLS-R 300M speech model (trained on 128 languages) with a classifier that reads all 24 layers.
  340.8 M parameters. It was chosen because earlier detectors were at chance level (EER about 50 %) on Urdu in the LUMS dataset paper.
- **Port:** we re-implemented it on Hugging Face `transformers` (no old fairseq/torch stack) and verified it against the published ONNX model
  (max difference 3.7e-4 in log-probability on 23 windows, same decisions).
- **Score:** log-odds of "real" versus "fake" (the raw probability saturates and creates ties). A clip is accepted as real if its score is above a threshold chosen on development data only.
- **Input:** a fixed 4.04 s window (64,600 samples); shorter clips are repeated.

## 3. Data
- **LUMS Urdu deepfake dataset** (CC BY-NC 4.0): real speech and fakes from two older TTS systems (VITS, Tacotron). The public release has 6,794 files from 17 speakers.
  Split by speaker, never by clip: 8 train / 4 dev / 5 evaluation speakers.
- **Two data problems found and fixed:** (1) all Tacotron fakes were 20 kHz and all VITS fakes 16 kHz, so file bandwidth leaked the label; every file is now band-limited to 7 kHz
  (energy above 7.2 kHz is about 5e-10 in all groups afterwards). (2) 198 files were exact duplicates; 99 were removed (none across splits).
- **Test conditions, fixed once and stored:** E1 clean; E2 telephone (8 kHz, 300–3400 Hz band, noise at 15 dB SNR); E3 = E2 plus Opus 16 kbps compression.
  The evaluation set was frozen (SHA-256 hashes recorded) before any model was scored. It is never used for training, threshold choice, or model selection.
- **Modern clones (EVAL-OSC):** real speakers from Mozilla Common Voice Urdu (CC0), cloned with OmniVoice (Apache-2.0), each clone saying the same sentence as a real clip.
  18 evaluation speakers, 206 real + 206 clones. These clones were MP3-compressed like Common Voice so file format does not give them away.

## 4. Training (model ft1)
Fine-tuned from the published checkpoint on the 8 LUMS training speakers: frozen convolutional front end, AdamW (3e-6 backbone, 3e-5 head), mixed precision,
weighted loss, early stopping on the development set (mean of clean and telephone EER). Both classes get identical random channel augmentation
(noise, telephone band-limit, Opus, level changes) so "sounds like a phone" cannot mean "fake". Ten epochs on a T4 GPU; best epoch 7.

## 5. Results on LUMS fakes (EVAL-LUMS, one scoring pass)
| EER % (lower is better) | E1 clean | E2 telephone | E3 telephone + Opus |
|---|---|---|---|
| Published model, no training | 10.88 | 26.02 | 32.98 |
| **ft1 (ours)** | **3.21** | **10.68** | **12.98** |

Reduction of 70 %, 59 % and 61 %. AUC went from 0.955/0.822/0.746 to 0.995/0.960/0.948. VITS is the harder attack (ft1 EER 4.6/14.6/17.2 %; Tacotron 0.8/4.1/5.7 %).
One fixed threshold does not suit every channel (real-speech scores drop on telephone audio), so the deployed threshold must be calibrated on the real call channel.

## 6. Honest negative result: modern clones (EVAL-OSC, one pass)
| EER % | E1 clean | E2 telephone | E3 telephone + Opus |
|---|---|---|---|
| Published model | 30.10 | 45.63 | 41.75 |
| ft1 | 27.18 | 45.15 | 43.69 |

Chance level is 50 %. ft1 learned the two LUMS generators and does not transfer to a modern zero-shot cloner; telephone audio removes what little signal remains
(AUC 0.59). At the development threshold, ft1 accepts 66.5 % of clean clones, or rejects 54 % / 68 % of real callers on E2 / E3. A threshold cannot fix an AUC near 0.55.
Conclusion of this section: ft1 is validated against LUMS-type attacks only and must not be presented as protection against modern voice cloning.

## 7. Second attempt: ft2 (trained with modern clones)
**Idea.** Train a new model (from the published checkpoint, not from ft1, to avoid forgetting) on LUMS plus real Common Voice clips plus OmniVoice clones of 150 new speakers.
**Pre-declared rules** (written before any ft2 number existed):
R1 EVAL-LUMS EER within 3 points of ft1 on each condition; R2 EVAL-OSC E2 and E3 EER at most 30 % with AUC at least 0.75; R3 an unseen clone generator is reported whatever the result.

**Data-quality problems found by listening (good evidence of care):**
1. Clones were read faster with no pauses (raw length ratio 0.75). Fix: for half of the pairs, clones were regenerated with OmniVoice's target-duration setting (ratio 0.86).
2. Clones were studio-clean while real Common Voice clips contain hum and room noise: a noise floor would be a free label. Fix: for half of the clones, the paired real clip's own quietest 0.4 s (its room tone) is mixed under the clone at its original level. Real clips are never altered.
Both halves are chosen by a fixed hash so the build is reproducible. Clean clones remain in training, because real attackers' clones are clean.

**Data size:** 180 new speakers (150 train, 30 dev; 87+19 male, 37+7 female, 26+4 unknown), 12 real + 12 clones each, minus clones flagged as odd length (5.4 %). Males dominate; gender-wise results are not claimed.

**Results [FILL after scoring]:**
| EER % | E1 | E2 | E3 | rule |
|---|---|---|---|---|
| ft2 on EVAL-LUMS | [FILL] | [FILL] | [FILL] | R1 vs 3.21 / 10.68 / 12.98 (+3 allowed) |
| ft2 on EVAL-OSC | [FILL] | [FILL] | [FILL] | R2 ≤ 30 % on E2, E3 with AUC ≥ 0.75 |
| ft2 on unseen generator (XTTS) | [FILL or "not run"] | | | R3 |

**Reading [FILL]:** if R1 and R2 hold: the detector catches OmniVoice-type clones (same generator, new speakers). Only a good R3 supports "generalises to unseen generators".
If R2 fails: report as a negative result; the clone-detection problem on telephone audio remains open.

## 8. Limitations (state all of them)
- Telephone channel is **simulated**, not real GSM/AMR calls; real-call error is expected to be at or above E2.
- Evaluation clones come from one generator family (OmniVoice); fakes in training also OmniVoice (ft2). Other generators untested unless R3 was run.
- Few speakers (5 LUMS evaluation, 18 Common Voice evaluation): confidence intervals of about ±4–5 EER points at 206 clips.
- Common Voice clips are short and noisy, LUMS clips long and studio-clean: domain shift in both directions.
- Remaining shortcut risks after the fixes: noise under the speech itself is not reproduced; pace-matched clones still sound unnatural in places; Common Voice real versus clone is still a confound. Mitigation: compare detector AUC with a cheap-feature baseline (duration, loudness, noise floor).
- 340 M parameters: CPU latency in the Awaaz backend is not yet measured (target ≤ 3 s). The detector scores silence as "real", so it must run after the Gatekeeper's no-speech check.
- ft2 trained for 6 epochs because of the schedule (ft1's best epoch was 7 of 10).

## 9. Ethics and licences
Real voices: Common Voice Urdu (CC0), anonymous speaker IDs, no attempt to identify anyone. A CC0 licence is not the speaker's consent to be cloned, so clones are used only
for defensive detector testing, kept on private storage, never published, and deleted after the project. ElevenLabs was not used for third-party voices (its policy requires the
cloned person's consent). OmniVoice's model card forbids unauthorised cloning; this use is defensive research. Licences: LUMS CC BY-NC 4.0, Common Voice CC0, OmniVoice Apache-2.0, XLSR-SLS MIT.

## 10. Conclusion [adjust after ft2]
Fine-tuning with channel augmentation cut error on Urdu TTS fakes by 59–70 %, including on telephone audio (EER 10.7 %, E2). The same model fails against a modern zero-shot cloner (EER 27–45 %),
which we report openly. [FILL: ft2 outcome in one sentence.] Next steps: real-codec call tests (GSM/AMR), more clone generators, and measuring CPU latency for integration into Awaaz.
