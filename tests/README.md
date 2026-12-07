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
| CT-01 | Whisper "small" liveness on 30 random challenges | `UrduASRInference` + `LivenessValidator` |

## How to run the tests

> **Where:** the repository root (the folder that contains `backend/`, `bank-backend/` and `tests/`).
> **Shell:** a normal Git Bash window (not VS Code's terminal; see *Memory* below).
> **Servers:** none needed. Stop the backends and frontends first to free RAM.

### Step 0: one-time setup

Activate the backend virtual environment (it already has every library the project uses), then add pytest:

```bash
cd "/e/Semester-7-8-9/Semester 8/FYP/Repos/Telephony-Speaker-Verification/Telephony-Speaker-Verification"
source backend/venv/Scripts/activate

pip install -r tests/requirements-test.txt --dry-run   # optional: shows it adds only pytest, iniconfig, pluggy
pip install -r tests/requirements-test.txt
```

### Step 1: main run (unit + deepfake logic)

```bash
python -m pytest tests -v
```

| | |
|---|---|
| **Runs** | UT-01 to UT-15 and DF-01 to DF-04 |
| **Needs** | nothing: no models, no servers, no database |
| **Time** | ~20 s (mostly importing torch and the audio libraries) |
| **Expected** | `125 passed, 3 deselected` (the 3 deselected are the heavy tests below) |

### Step 2: real deepfake model (DF-05)

```bash
python -m pytest tests/deepfake/test_df05_real_checkpoint.py -m model -v
```

| | |
|---|---|
| **Runs** | DF-05: loads `backend/models/deepfake_xlsr_sls_ft2.pt` the way the API does and scores clips |
| **Needs** | the checkpoint file (skips itself if absent), ~2.4 GB free RAM |
| **Time** | ~20 s |
| **Expected** | `2 passed` |

### Step 3: real Whisper liveness (CT-01)

```bash
python -m pytest tests -m slow -s
```

| | |
|---|---|
| **Runs** | CT-01: 30 random challenges through Whisper "small", as in the report's liveness table |
| **Needs** | `backend/data/audio_digits/0-9.wav` and the cached Whisper "small" weights |
| **Time** | about 4 minutes on the project laptop (~8 s per answer) |
| **Expected** | `1 passed`; correct answers accepted ≥ 27 / 30 (project laptop: 28 / 30) |
| **Output** | per-challenge table in `tests/results/ct01_whisper_liveness_latest.txt` (`-s` also prints the summary) |

### Handy variations

```bash
python -m pytest tests                                            # same as step 1, one dot per test
python -m pytest tests/unit -v                                    # only UT-01 to UT-15
python -m pytest tests/deepfake -v                                # only DF-01 to DF-04
python -m pytest tests/unit/test_ut09_command_understanding.py -v # a single test case
python -m pytest tests -v | tee tests/results/unit_and_deepfake_results.txt   # save a run for the record
```

### Memory

Steps 2 and 3 each load a large model, so they are **excluded from the default run** and run on their own.
Loading the deepfake model on top of everything step 1 imports crashed `torch.load` on the project laptop
(Windows "access violation"); in its own process it loads exactly as the API does. Running the tests while
all five services, Docker Desktop and VS Code are open can also run the laptop out of memory (VS Code
"reason: oom"), so close them first.

### Results on the project laptop (Windows 11, Python 3.11.9, 2026-12-07)

| Step | Command | Result |
|------|---------|--------|
| 1 | `python -m pytest tests -v` | **125 passed**, 3 deselected in 19.3 s |
| 2 | `python -m pytest tests/deepfake/test_df05_real_checkpoint.py -m model -v` | **2 passed** in 19.0 s |
| 3 | `python -m pytest tests -m slow -s` | **28 / 30** correct answers accepted (93.3 %); median 7.7 s per answer; 4 min 14 s in total |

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

- `results/unit_and_deepfake_results.txt`: a full verbose run (cloud replica; 124 passed there because the
  digit clips and checkpoint were not present). The laptop results are in the table under *How to run*.
- `results/ct01_whisper_liveness_latest.txt`: written by step 3.
