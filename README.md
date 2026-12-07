# AwaazOnboard: Voice-as-a-Service Biometric Authentication for Urdu

![Python](https://img.shields.io/badge/Python-3.11-3776AB?style=for-the-badge&logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-2.1_CPU-EE4C2C?style=for-the-badge&logo=pytorch&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.109-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-16-000000?style=for-the-badge&logo=nextdotjs&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1?style=for-the-badge&logo=postgresql&logoColor=white)
![Tests](https://img.shields.io/badge/tests-pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)

A voice-biometric identity platform for **Urdu speakers over telephone-quality audio**, with a mock bank that uses it.
A caller proves who they are by speaking three random digits: the system checks that a single live person is speaking,
that the voice is not an AI clone, that the right digits were said, and that the voice matches the enrolled customer.

Final Year Project (BS Computer Science / FinTech), FAST-NUCES Islamabad, Session 2022–2026.

---

## Contents

1. [What it does](#what-it-does)
2. [The verification pipeline](#the-verification-pipeline)
3. [Results at a glance](#results-at-a-glance)
4. [The models](#the-models)
5. [Tech stack](#tech-stack)
6. [Repository layout](#repository-layout)
7. [Getting started (first-time setup)](#getting-started-first-time-setup)
8. [Running the system](#running-the-system)
9. [Using the system (demo walkthrough)](#using-the-system-demo-walkthrough)
10. [Deepfake detector settings](#deepfake-detector-settings)
11. [Tests](#tests)
12. [API reference](#api-reference)
13. [Troubleshooting](#troubleshooting)
14. [Documentation](#documentation)
15. [Team, licences and ethics](#team-licences-and-ethics)

---

## What it does

The repository holds two applications that talk to each other.

| | **Awaaz** (identity provider) | **FinSecure** (mock bank) |
|---|---|---|
| Who uses it | Bank agents (staff) | Bank customers |
| Backend | `backend/`: FastAPI on **:8000** | `bank-backend/`: FastAPI on **:8001** |
| Frontend | `frontend/`: enterprise console on **:3000** | `bank-frontend/`: banking portal on **:3001** |
| Does | Enrols customers' voices (3 takes), verifies callers, keeps logs and dashboards, role-based access (super admin vs agents) | Voice login through Awaaz, then **Urdu voice banking**: "mera balance batao", "paanch sau rupay Ali ko bhejo" |
| Security extras | Deepfake (AI-clone) detector, forensic logs page, sandbox (playground) | Every voice command is re-verified with Awaaz; transfers ≥ PKR 10,000 need a spoken confirmation within 120 s |

---

## The verification pipeline

```mermaid
flowchart LR
    A[Caller speaks the<br/>3 random digits] --> B[0. Gatekeeper<br/>pyannote diarization]
    B -- no speech / 2+ speakers --> X[Rejected]
    B --> C[0.5 Deepfake detector<br/>XLSR-SLS ft2]
    C -- enforce mode and suspected clone --> X
    C --> D[1. Liveness<br/>Whisper small + fuzzy match ≥ 80%]
    D -- wrong digits --> X
    D --> E[2. Voice match<br/>fine-tuned ECAPA-TDNN, cosine ≥ 0.2393]
    E -- different voice --> X
    E --> F[Authenticated]
```

| Stage | Question it answers | Model | Rule |
|---|---|---|---|
| **0. Gatekeeper** | Is exactly one live person speaking? | pyannote speaker diarization 3.1 | rejects silence and multiple speakers (coercion) |
| **0.5 Deepfake detector** | Is this a real human voice or an AI clone? | XLSR-SLS, fine-tuned (ft2) | log-odds score > −0.8783 = real; **monitor mode** by default |
| **1. Liveness** | Did they say *this* call's digits? | Whisper "small" (Urdu) | ≥ 80% match with the one-time challenge |
| **2. Voice match** | Is it the enrolled customer? | ECAPA-TDNN, triplet fine-tuned on Urdu telephone audio | max cosine vs clean + telephone template ≥ 0.2393 |

The Gatekeeper runs first and stops early, so silent or multi-speaker recordings never reach the heavier models.
The deepfake detector must come after it because it scores silence as "real".

---

## Results at a glance

| What | Result |
|---|---|
| Speaker verification EER (clean enrolment vs telephone verification, 10,000 trials) | **9.37%** (pretrained baseline 12.96%) |
| Deepfake detector EER on modern voice clones, telephone audio | **19.42%** (released model 45.63%) |
| Deepfake detector EER on modern voice clones, clean audio | **4.37%** (released model 30.10%) |
| Liveness: correct spoken answers accepted (Whisper "small", 30 challenges) | **28 / 30** (93.3%) |
| Automated tests | **125 passed** (+ DF-05 real model 2 passed, CT-01 Whisper) |

Full tables and how each number was measured are in [The models](#the-models) and in the FYP-II report (`report/`).

---

## The models

### 1. Gatekeeper: pyannote speaker diarization

- `pyannote/speaker-diarization-3.1` (with `segmentation-3.0`), gated on Hugging Face: needs an `HF_TOKEN` whose account accepted both models' terms.
- Rejects recordings with **no human speech** and with **more than one speaker** (a coercer, a bystander, a TV).
- Code: `backend/src/verification/gatekeeper.py`.

### 2. Deepfake detector: XLSR-SLS (fine-tuned "ft2")

**Model.** XLSR-SLS (Zhang et al., ACM MM 2024, MIT licence), started from its released checkpoint: a multilingual
**XLS-R 300M** front end (pre-trained on 128 languages) whose 24 transformer layers are weighted by an **SLS**
classifier. 340.8 M parameters; input is one fixed 4.04 s window (64,600 samples at 16 kHz), shorter clips are tiled.
It was re-implemented on Hugging Face `transformers` and checked against the official ONNX release
(largest output difference 3.7 × 10⁻⁴ on 23 windows, identical decisions). Score = log p(real) − log p(fake).

**Data.**

| Set | Content | Use |
|---|---|---|
| LUMS Urdu deepfake dataset (CC BY-NC 4.0) | real Urdu speech + VITS and Tacotron fakes, split **by speaker** 8 / 4 / 5 (3,088 / 1,593 / 1,995 files) | train / dev / test |
| EVAL-OSC | Mozilla Common Voice Urdu (CC0) speakers + **OmniVoice** clones of the same sentences; 18 unseen speakers, 206 real + 206 clones | test (modern clones) |
| CAL-OSC | 7 more speakers, kept aside | future threshold calibration |
| ft2 extra training data | 150 new Common Voice speakers: 1,706 real clips + 1,706 OmniVoice clones | ft2 training only |

Two dataset faults were found and fixed before training: every Tacotron fake was stored at 20 kHz while real files
were 16 kHz (the sample rate alone would reveal the label), so all audio is band-limited to 7 kHz; and 99 duplicate
files were removed. Each test set comes in three versions: **E1 clean**, **E2 telephone** (8 kHz, 300–3,400 Hz,
15 dB SNR, the same recipe as the system's telephony simulator) and **E3 telephone + Opus 16 kbit/s** (browser codec).

**Training recipe** (ft1 on LUMS; ft2 = LUMS + the Common Voice clones above):

| Setting | Value |
|---|---|
| Trainable | 24 transformer blocks, feature projection, classifier (convolutional encoder frozen) |
| Optimiser | AdamW; lr 3 × 10⁻⁶ backbone, 3 × 10⁻⁵ classifier; weight decay 10⁻⁴ |
| Batch / loss | effective batch 16, mixed precision; class-weighted cross-entropy |
| Augmentation | **label-blind**: real and fake get the same random noise, impulses, telephone channel (8 kHz, 10–30 dB SNR), Opus (12–32 kbit/s) and level, so "sounds like a phone" cannot be learned as "fake" |
| Selection | lowest mean development EER over clean and telephone audio |
| Epochs / hardware | ft1: 10 epochs (best at 7); ft2: 6 epochs; one NVIDIA T4 (Google Colab) |

**Results** (EER, lower is better; AUC in brackets; each model scored **once** on hash-frozen test sets):

| Test set | Released model | ft1 | **ft2 (deployed)** |
|---|---|---|---|
| LUMS, E1 clean | 10.88% (0.955) | **3.21%** (0.995) | 10.03% (0.975) |
| LUMS, E2 telephone | 26.02% (0.822) | **10.68%** (0.960) | 11.58% (0.957) |
| LUMS, E3 tel. + Opus | 32.98% (0.746) | 12.98% (0.948) | **10.98%** (0.960) |
| Modern clones, E1 clean | 30.10% (0.744) | 27.18% (0.782) | **4.37%** (0.989) |
| Modern clones, E2 telephone | 45.63% (0.589) | 45.15% (0.591) | **19.42%** (0.905) |
| Modern clones, E3 tel. + Opus | 41.75% (0.612) | 43.69% (0.595) | **17.96%** (0.908) |

- Urdu fine-tuning works on older fakes: ft1 cut the released model's LUMS error by 70% (clean) and 59% (telephone).
- Modern clones need modern training data: ft1 was near chance on OmniVoice clones over the phone (45%); ft2 cut it to 19.4%.
- ft2 is deployed because it is the stronger model on telephone audio, the system's real use case.
- Not tested on an unseen cloning tool, so generalisation beyond OmniVoice-type clones is not claimed.

**In the service.** Runs in `/authenticate/verify` and `/authenticate/continuous`, right after the Gatekeeper, with
exactly the evaluation's preprocessing (7 kHz low-pass → trim → peak 0.95 → one window), so live scores are on the
same scale as the table. CPU cost: ~5 s to load, ~2.4 GB RAM, ~0.7 s per attempt. **Monitor mode is the default**
(score shown and logged, decision unchanged) because at the development threshold ft2 still rejects about 24% of real
Common Voice clips on telephone audio; the threshold has to be calibrated before enforce mode is switched on.
Code: `backend/src/verification/spoof_detector.py`, `xlsr_sls.py`; training pipeline: `deepfake/` (Colab).

### 3. Liveness: Whisper "small" + challenge matching

- Each attempt gets a fresh, cryptographically random **3-digit challenge**, played as Urdu audio.
- Whisper "small" transcribes the answer (Urdu, digit vocabulary prompt); the words are mapped to digits and compared
  with the challenge by fuzzy sequence matching; **≥ 80%** passes. A pre-recorded answer to an old challenge does not
  contain the new digits.
- Measured with the real model (test CT-01, project laptop): **28 / 30** correct answers accepted (93.3%), median 7.7 s
  per answer on the laptop CPU.
- Code: `backend/src/verification/digit_asr.py`, `liveness_validator.py`, `challenge_generator.py`.

### 4. Voice match: ECAPA-TDNN fine-tuned for Urdu telephone audio

- **Base:** SpeechBrain `spkrec-ecapa-voxceleb` (English), 192-dimensional speaker embeddings.
- **Data:** Mozilla Common Voice Urdu; **340 speakers** for training, **20 held out** for evaluation. Every training clip
  was passed through the telephony simulator: **42,585 telephone-quality training files**.
- **Loss:** triplet margin loss, max(0, d(a,p) − d(a,n) + 0.2), which shapes the embedding space directly for cosine scoring.
- **Settings:** Adam, lr 5 × 10⁻⁵, batch 12, 15 epochs, NVIDIA T4.
- **Multi-template enrolment:** each customer is stored as a clean template **and** a simulated-telephone template
  (`backend/src/audio/simulator.py`: 8 kHz, 300–3,400 Hz band-pass, line noise); a call is matched against both.

Evaluation on the hardest case, **clean enrolment vs telephone verification**: 100 clean enrolments × 100 telephone
attempts from the 20 held-out speakers = 10,000 trials (500 genuine, 9,500 impostor); EER found with Brent's method.

| Configuration | EER |
|---|---|
| Pretrained English ECAPA-TDNN (baseline) | 12.96% |
| Fine-tuned with plain cross-entropy | 20.52% (worse) |
| Triplet fine-tune + simulated-telephone enrolment | 10.60% |
| **Triplet fine-tune + multi-template enrolment (deployed)** | **9.37%** (threshold 0.2393) |

Agents see a "UX score" (match 0.80–1.00, non-match 0.00–0.79); the logs page converts it back to the raw cosine and
its margin from the threshold.

---

## Tech stack

| Layer | Tools |
|---|---|
| ML | PyTorch 2.1 (CPU), SpeechBrain 0.5.16 (ECAPA-TDNN), pyannote.audio 3.1.1, openai-whisper (small), Hugging Face transformers 4.40 (XLSR-SLS) |
| Backends | Python 3.11, FastAPI 0.109, Uvicorn, SQLAlchemy 2, passlib/bcrypt, pydub + ffmpeg |
| Data | PostgreSQL 15 (Awaaz, in Docker), SQLite (bank ledger) |
| Frontends | Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4 |
| Training | Google Colab (T4), Google Drive |
| Testing | pytest 8 |
| Deployment | `run_local.bat` (local), Docker Compose (5 services) |

---

## Repository layout

```
backend/                 Awaaz API (:8000)
  main.py                  all routes, auth, RBAC, pipeline orchestration
  src/verification/        gatekeeper, digit_asr, liveness_validator, challenge_generator,
                           ecapa_engine, enrollment, spoof_detector, xlsr_sls
  src/audio/simulator.py   telephony simulator (used at enrolment)
  src/database.py          Postgres engine (falls back to in-memory SQLite if unreachable)
  src/models.py            ORM: User, Customer, CustomerEnrollment, AuthLog, SpoofLog, ...
  models/                  model weights (git-ignored, see below)
  data/audio_digits/       Urdu digit prompts 0-9.wav (git-ignored)
bank-backend/bank_main.py FinSecure API (:8001): login proxy, Urdu ASR + command parser, ledger
frontend/                 Awaaz enterprise console (:3000)
bank-frontend/            FinSecure portal (:3001)
deepfake/                 deepfake detector training and evaluation pipeline (Colab notebook + scripts)
tests/                    pytest suite + manual system test checklist (see tests/README.md)
report/                   FYP-II final report (LaTeX)
docs/                     architecture, progress log, deepfake tracker, demo Q&A
run_local.bat             start the whole stack locally in one terminal
start.bat, docker-compose.yml   Docker deployment
```

---

## Getting started (first-time setup)

These steps are for **Windows** with **Git Bash** (the project laptop setup). Do them once.

### 1. Install the prerequisites

| Tool | Version | Why |
|---|---|---|
| Python | 3.11 | backends |
| Node.js | 20 or newer | frontends |
| ffmpeg | any recent, **on PATH** | audio decoding (pydub, Whisper) |
| Docker Desktop | any recent | runs PostgreSQL |
| Git | any | |
| Hugging Face account | | token with access to `pyannote/speaker-diarization-3.1` and `pyannote/segmentation-3.0` (accept both terms on their model pages) |

### 2. Clone the repository

```bash
git clone https://github.com/Haseeb-Sultan-NU/AwaazOnBoard-Voice-Based-Authentication-System.git
cd AwaazOnBoard-Voice-Based-Authentication-System
```

### 3. Add the files that are not in git

Weights, audio prompts and voiceprints are large or private, so they are git-ignored. Copy them into place:

| File | Where | Notes |
|---|---|---|
| `best_urdu_triplet_ecapa.pth` | `backend/models/` | fine-tuned ECAPA (~83 MB). Without it the API silently uses the English base model |
| `deepfake_xlsr_sls_ft2.pt` | `backend/models/` | deepfake detector (~0.7 GB; = Drive `checkpoints/ft2/ft2_best.pt`). Optional: without it the detector switches itself off |
| `0.wav` … `9.wav` | `backend/data/audio_digits/` | Urdu digit prompts for the challenge audio |

Create `backend/.env` with your Hugging Face token:

```
HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxxxxxx
```

### 4. Create the Python environment

```bash
cd backend
python -m venv venv
source venv/Scripts/activate
pip install torch==2.1.0+cpu torchaudio==2.1.0+cpu --extra-index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cd ..
```

Install torch **first** with that exact command (CPU wheels); `requirements.txt` deliberately leaves it out.
The bank backend uses the same venv.

### 5. Install the frontends

```bash
cd frontend && npm install && cd ..
cd bank-frontend && npm install && cd ..
```

### 6. Create the PostgreSQL container (once)

```bash
docker run -d --name awaaz-postgres \
  -e POSTGRES_USER=admin -e POSTGRES_PASSWORD=secret -e POSTGRES_DB=awaazonboard \
  -p 5432:5432 -v awaaz_pgdata:/var/lib/postgresql/data postgres:15
```

The backend connects to `postgresql://admin:secret@localhost:5432/awaazonboard` by default. The tables are created
automatically on the first start. **Do not run `alembic upgrade head`**: the migrations are out of date.

### 7. First start downloads Whisper

The first time the Awaaz backend starts it downloads Whisper "small" (~460 MB) into `~/.cache/whisper/`; the bank
backend then reuses that file. Do this first start with internet.

---

## Running the system

### Option A: one terminal, one command (recommended)

1. Open **Docker Desktop** and wait for "Engine running".
2. From the repository root, run (or double-click):

```bash
./run_local.bat
```

What it does, in one window:

| Step | |
|---|---|
| Postgres | finds your Postgres container and starts it (skips if port 5432 is already in use) |
| Awaaz API (:8000) | starts first and loads every model (~1 minute) |
| Bank API (:8001) | starts **only after** Awaaz answers `/health`, so the two model loads don't hit RAM at once |
| Console (:3000) and Bank UI (:3001) | start immediately |

Every log line is tagged `[AWAAZ]`, `[BANK]`, `[CONSOLE]` or `[BANK-UI]`. **One Ctrl+C stops everything**
(answer `Y` to "Terminate batch job?"). Postgres keeps running in Docker.

It is ready when you see `[AWAAZ] ✅ All models loaded! API is ready to receive traffic.` followed by
`[BANK] INFO: Application startup complete.`

> The first run downloads two small helpers (`concurrently`, `wait-on`) through npx; run it once with internet.

### Option B: four terminals (manual)

Start Postgres first (`docker start awaaz-postgres`), then one terminal each, from the repository root:

```bash
# 1. Awaaz API (start first, wait for "All models loaded")
cd backend && source venv/Scripts/activate
uvicorn main:app --port 8000

# 2. Bank API
cd bank-backend && source ../backend/venv/Scripts/activate
uvicorn bank_main:app --port 8001

# 3. Admin console
cd frontend && npm run dev

# 4. Bank UI
cd bank-frontend && npm run dev -- -p 3001
```

### Option C: Docker (all five services in containers)

```bash
cp .env.example .env            # set DOCKER_USER and HF_TOKEN
docker compose build            # needs the weights and digit WAVs in place (see step 3)
docker compose up -d
```

On another machine with the images already pushed: `start.bat` (pulls and starts them).

### Where to open

| | URL |
|---|---|
| FinSecure bank | http://localhost:3001 |
| Awaaz admin console | http://localhost:3000 |
| Awaaz API docs (Swagger) | http://localhost:8000/docs |
| Bank API docs | http://localhost:8001/docs |

---

## Using the system (demo walkthrough)

**Logins** (seeded on an empty database):

| Who | CNIC | Password |
|---|---|---|
| Super administrator (sees everything) | `0000000000000` | `admin123` |
| Agent | `1111111111111` | `demo123` |

Bank accounts (PKR 50,000 each): `1111111111111` (Haseeb Sultan), `3333333333333` (Ayesha Siddiqui).

1. **Enrol a customer:** console → *Voice Enrollment* → CNIC + name → record three takes.
2. **Verify:** console → *Authenticate* → CNIC → *Initiate Challenge* → speak the three digits → *Verify Identity*.
   Four cards show the result: Gatekeeper, **Deepfake Check**, ASR Liveness, Voice Match.
3. **Logs:** console → *Logs*: every attempt with its verdict, blocking stage, deepfake score, raw cosine and timing.
4. **Bank login:** bank UI → CNIC of an enrolled customer with a bank account → *Request Challenge* → speak the digits.
   The dashboard shows the deepfake check of the sign-in at the top.
5. **Voice banking (Urdu):** press the microphone and say, for example:
   - "میرا بیلنس بتاؤ" (*mera balance batao*): balance
   - "پانچ سو روپے علی کو بھیجو" (*paanch sau rupay Ali ko bhejo*): PKR 500 sent at once
   - "بیس ہزار روپے علی کو بھیجو" (*bees hazaar …*): ≥ PKR 10,000, so the bank asks for a spoken
     confirmation: "ہاں کنفرم کرو" (*haan confirm karo*) within 120 s, or "نہیں" to cancel.

   Every command is re-verified against the customer's voiceprint before money moves. If a check fails, *Inspect*
   opens the forensic audit (blocking factor, cosine gauge, each security check).

---

## Deepfake detector settings

Set these environment variables before starting the Awaaz backend (e.g. in `backend/.env`):

| Variable | Default | Meaning |
|---|---|---|
| `AWAAZ_SPOOF_MODE` | `monitor` | `off` (not loaded) · `monitor` (score and log, never change the decision) · `enforce` (reject suspected clones as "Deepfake Suspected") |
| `AWAAZ_SPOOF_THRESHOLD` | `-0.8783` | log-odds threshold; a score above it counts as real (ft2's development EER point) |
| `AWAAZ_SPOOF_CKPT` | `models/deepfake_xlsr_sls_ft2.pt` | checkpoint path (relative to `backend/`) |

Startup prints `✅ Deepfake detector loaded (xlsr-sls-ft2, mode=monitor, threshold=-0.8783, …)`, and every scored
attempt prints `[DEEPFAKE] score=… verdict=… mode=…`. In the UIs a score shows as **Real** (green),
**Flagged** (amber: suspected clone, monitor only), **Blocked** (red: enforce mode) or **Skipped** (Gatekeeper stopped
the attempt first).

---

## Tests

A pytest suite runs the real project code with **no models, no servers and no real database** (Awaaz falls back to
in-memory SQLite, the bank uses a throwaway ledger). Full guide: [`tests/README.md`](tests/README.md).

| Step | Command (from the repo root, backend venv active) | Expected |
|---|---|---|
| 0. once | `pip install -r tests/requirements-test.txt` | adds pytest only |
| 1. main run | `python -m pytest tests -v` | **125 passed** (~20 s) |
| 2. real deepfake model | `python -m pytest tests/deepfake/test_df05_real_checkpoint.py -m model -v` | **2 passed** |
| 3. real Whisper liveness | `python -m pytest tests -m slow -s` | **1 passed**, 28 / 30 (~4 min) |

| Group | Covers |
|---|---|
| UT-01 – UT-15 (`tests/unit/`) | the 15 unit test cases of the report: CNIC validation, score mapping, log classification, super admin, liveness matching, challenge generation, spoken prompt, telephony simulator, Urdu command parsing, recipient, confirmation, tokens, expiry, ledger limits, bank CNIC |
| DF-01 – DF-05 (`tests/deepfake/`) | detector preprocessing, modes and fail-safe, decision rule, integration in Awaaz and the bank, real checkpoint |
| CT-01 (`tests/component/`) | Whisper "small" on 30 random challenges |
| ST-01 – ST-18 (`tests/system/SYSTEM_TESTS.md`) | manual end-to-end checklist for both UIs |

Run steps 2 and 3 on their own with the servers stopped: each loads a large model.

---

## API reference

Interactive docs with every parameter: http://localhost:8000/docs and http://localhost:8001/docs.

**Awaaz (:8000)**

| Method | Path | Purpose |
|---|---|---|
| POST | `/login`, `/signup`, `/logout` · GET `/me` | agent session (HttpOnly cookie) |
| POST | `/customers/enroll` · DELETE `/customers/enroll` | enrol / revoke a customer's voice |
| GET | `/enroll/check/{cnic}` | is this CNIC enrolled? |
| POST | `/authenticate/challenge` | new session + 3-digit challenge |
| GET | `/authenticate/audio/{session_id}` | challenge as Urdu audio |
| POST | `/authenticate/verify` | full pipeline on the spoken answer (returns all scores incl. `spoof_check`) |
| POST | `/authenticate/continuous` | re-verification of a voice command (no challenge) |
| GET | `/logs`, `/dashboard/stats`, `/enrollments`, `/authenticate/sessions` | telemetry for the console (scoped by role) |
| GET | `/health` | liveness probe |

**FinSecure (:8001)**

| Method | Path | Purpose |
|---|---|---|
| POST | `/bank/login` | voice login via Awaaz; returns the account and the sign-in deepfake check |
| POST | `/bank/command` | Urdu voice command: transcribe, re-verify the voice, check balance / transfer / confirm |
| GET | `/` | health and ASR status |

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `[AWAAZ] … exited with code 3221225477` or Windows "access violation" | out of memory while loading models. Close other apps (Chrome tabs, VS Code), keep Docker Desktop, and run again |
| Bank starts before `[AWAAZ] All models loaded` | an old backend is still running on :8000. Check `netstat -ano \| findstr "LISTENING" \| findstr ":8000 :8001"` and end it: `taskkill //PID <pid> //F` |
| Console shows `ECONNREFUSED … :8000` | the Awaaz backend is not running; start it (or `run_local.bat`) |
| `/login` returns 503, data disappears on restart | Postgres was unreachable, so the API fell back to in-memory SQLite. Start the Postgres container and restart the backend |
| Logged out after editing backend code | sessions live in memory; `--reload` restarts clear them. Log in again |
| Gatekeeper fails to load | `HF_TOKEN` missing in `backend/.env`, or the pyannote terms not accepted on Hugging Face |
| No `[DEEPFAKE]` lines | `backend/models/deepfake_xlsr_sls_ft2.pt` missing or misnamed, or `AWAAZ_SPOOF_MODE=off` |
| Audio errors on upload | ffmpeg is not on PATH |
| VS Code closes with "reason: oom" | the laptop ran out of RAM; run the stack (or the tests) from a plain Git Bash window |
| `npm install` reports vulnerabilities | advisories in dev dependencies; harmless for a local demo. Don't run `npm audit fix` before a demo (it can jump major versions) |

---

## Documentation

| File | What |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | per-module map, every endpoint, data model, flows, configuration |
| [`docs/PROGRESS.md`](docs/PROGRESS.md) | status, known issues, decisions log |
| [`docs/DEEPFAKE_TRACKER.md`](docs/DEEPFAKE_TRACKER.md) | deepfake work: specifications, frozen-evaluation rules, run log |
| [`docs/REPORT_NOTES.md`](docs/REPORT_NOTES.md) | every deepfake decision, number and limitation |
| [`docs/DEMO_QA.md`](docs/DEMO_QA.md) | examiner-style questions and answers |
| [`tests/README.md`](tests/README.md) | test suite guide |
| `report/` | FYP-II final report (LaTeX, FAST Development template) |

---

## Team, licences and ethics

**Team:** Haseeb Sultan (22I-0874, CS), Tooba (22I-1357, CS), Zainab Tahir (22I-9848, FinTech), Fawad Liaqat (22I-2743, FinTech).
**Supervisor:** Mr. Muhammed Owais Idrees · **Co-supervisor:** Mr. Mehmood Ur Rehman.
Department of Computer Science and Department of Financial Technology, FAST-NUCES Islamabad.

**Datasets and models:** Mozilla Common Voice Urdu (CC0), LUMS Urdu deepfake dataset (CC BY-NC 4.0, academic use
only), OmniVoice (Apache-2.0), XLSR-SLS (MIT), SpeechBrain ECAPA-TDNN (Apache-2.0), pyannote (MIT, gated),
OpenAI Whisper (MIT).

**Ethics:** Common Voice voices were cloned only to test the detector; the clones are private, never published, and
will be deleted after the project. A commercial cloning service was not used because it requires the consent of the
person cloned. No dataset audio, voiceprint or model weight is committed to this repository.
