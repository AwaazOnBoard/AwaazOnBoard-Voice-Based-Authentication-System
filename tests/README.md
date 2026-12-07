# Tests — AwaazOnboard × FinSecure

Automated tests for the Awaaz identity provider (`backend/`) and the FinSecure bank (`bank-backend/`),
matching the testing chapter of the FYP-II report (Chapter 4, "Testing Details"). Every test imports
and calls the real project code; nothing is re-implemented, except the one inline formula noted in UT-02.

## Layout

| Folder | What | Report |
|--------|------|--------|
| `unit/` | `test_ut01` … `test_ut15`: one file per unit test case | Table "Unit Test Cases" (UT-01 to UT-15) |
| `deepfake/` | `test_df01` … `test_df05`: the XLSR-SLS deepfake detector stage | Section 4.4 |
| `component/` | `test_ct01_whisper_liveness.py`: real Whisper "small" on 30 challenges (slow) | Table "Liveness Stage Results" |
| `system/SYSTEM_TESTS.md` | ST-01 to ST-18: manual end-to-end checklist for the two UIs | Table "End-to-End System Test Cases" |
| `results/` | Saved outputs of the runs | |
| `conftest.py`, `pytest.ini` | Shared fixtures and configuration | |

| ID | Covers | Code under test |
|----|--------|-----------------|
| UT-01 | CNIC validation (422 on bad input) | `main.validate_cnic` |
| UT-02 | UX score mapping and its inverse | `main._raw_cosine_from_confidence` (+ inline formula) |
| UT-03 | Forensic log verdict / stage / channel | `main._classify_auth_log`, `main._auth_channel` |
| UT-04 | Super-administrator detection | `main._is_super_admin` |
| UT-05 | Liveness fuzzy matching (80 % pass mark) | `LivenessValidator.evaluate_challenge` |
| UT-06 | Random challenge generation | `ChallengeGenerator.generate_numeric_challenge` |
| UT-07 | Spoken prompt is mono 8 kHz WAV | `ChallengeGenerator.stitch_audio_prompt` |
| UT-08 | Telephone simulation (8 kHz, band-pass, no clipping) | `TelephonySimulator.process` |
| UT-09 | Urdu command understanding | `bank_main.parse_command` |
| UT-10 | Recipient extraction | `bank_main.parse_command` → `extract_recipient` |
| UT-11 | Confirmation decision (negation wins) | `bank_main.confirmation_decision` |
| UT-12 | Confirmation token rules | `create_pending` / `get_pending` / `discard_pending` |
| UT-13 | Confirmation expiry (120 s) | `get_pending` |
| UT-14 | Ledger debit and limits | `validate_transfer`, `execute_transfer` |
| UT-15 | Bank CNIC normalisation | `bank_main.normalize_cnic` |
| DF-01 | Preprocessing identical to the frozen evaluation | `spoof_detector.preprocess` |
| DF-02 | Modes and fail-safe (missing checkpoint → off, never raises) | `SpoofDetector.__init__` |
| DF-03 | Log-odds decision rule; monitor never blocks, enforce blocks | `SpoofDetector.score_file` (stub model) |
| DF-04 | `spoof_check` in Awaaz logs and the bank's security audit; vendored file parity | `main`, `bank_main.build_forensics` |
| DF-05 | Real ft2 checkpoint loads and scores end to end | `SpoofDetector` + `models/deepfake_xlsr_sls_ft2.pt` |
| CT-01 | Whisper "small" liveness: correct answers accepted, replays rejected | `UrduASRInference` + `LivenessValidator` |

## Running

From the repository root, with the backend venv active (it already has every library the code needs):

```bash
cd backend && source venv/Scripts/activate && cd ..      # Windows Git Bash
pip install -r tests/requirements-test.txt               # once: pytest

python -m pytest tests                  # unit + deepfake (about 20 s, most of it importing torch)
python -m pytest tests -v               # one line per test
python -m pytest tests/unit/test_ut09_command_understanding.py   # a single test case
python -m pytest tests -m slow -s       # CT-01 Whisper liveness (a few minutes on CPU)
python -m pytest tests/deepfake/test_df05_real_checkpoint.py -m model -v   # DF-05 real deepfake model
```

**Run the heavy tests on their own** (DF-05 and CT-01 are excluded from the default run). Each loads a large model;
on top of everything the default run imports, a laptop with limited RAM can crash inside `torch.load`
(Windows "access violation"). In a fresh process with nothing else open they load the same way the API does.

Save a run for the record:

```bash
python -m pytest tests -v | tee tests/results/unit_and_deepfake_results.txt
```

CT-01 writes its own per-challenge table to `tests/results/ct01_whisper_liveness_latest.txt`.

## Isolation: what the tests do *not* touch

- **No real database.** Awaaz is pointed at an unreachable address, so `src/database.py` falls back to
  in-memory SQLite. The bank uses a throwaway SQLite file in the system temp folder, never `bank_data.db`.
- **No servers.** Nothing needs to be running; the tests call functions directly.
- **No models (default run).** Models load in the FastAPI startup hooks, which unit tests never trigger.
  DF-03 replaces the 340 M-parameter detector with a stub so the decision rule is tested on its own.

## Skips

Some inputs are git-ignored, so the matching tests skip themselves when the file is missing:

| Test | Needs |
|------|-------|
| UT-07 (third case), CT-01 | `backend/data/audio_digits/0-9.wav` (CT-01 also needs `-m slow`) |
| DF-05 | `backend/models/deepfake_xlsr_sls_ft2.pt` (and `-m model`) |
| CT-01 | the cached Whisper "small" weights (downloaded by the backend's first start) |

## Results

`results/unit_and_deepfake_results.txt`: 124 passed, 3 skipped (the files above were not present
in that environment). On the project laptop, UT-07 and DF-05 run too.
