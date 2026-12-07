"""Shared fixtures for the AwaazOnboard / FinSecure test suite.

The suite imports the real project modules, never copies of them:
  * ``awaaz``  -> backend/main.py           (the Awaaz identity-provider API)
  * ``bank``   -> bank-backend/bank_main.py (the FinSecure bank API)

Isolation (nothing here touches real data):
  * Awaaz is pointed at an unreachable database, so src/database.py falls back to
    in-memory SQLite instead of the real PostgreSQL.
  * The bank ledger is a throwaway SQLite file in a temp folder, not bank_data.db.
  * No ML model is loaded: models load in the FastAPI lifespan / startup hooks,
    which the unit tests never trigger.
"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
BANK = ROOT / "bank-backend"

# Every backend path is relative to backend/ (models/..., data/...), so the suite runs from there.
os.chdir(BACKEND)
for p in (str(BACKEND), str(BANK)):
    if p not in sys.path:
        sys.path.insert(0, p)

os.environ["DATABASE_URL"] = "postgresql://tests:tests@127.0.0.1:1/unreachable"   # -> in-memory SQLite fallback
_BANK_DB = Path(tempfile.mkdtemp(prefix="finsecure_test_")) / "bank_test.db"
os.environ["BANK_DATABASE_URL"] = f"sqlite:///{_BANK_DB.as_posix()}"


@pytest.fixture(scope="session")
def awaaz():
    """backend/main.py, imported once (about 15 s: torch, speechbrain, pyannote, whisper)."""
    return importlib.import_module("main")


@pytest.fixture(scope="session")
def bank():
    """bank-backend/bank_main.py with its ledger tables created in the throwaway database."""
    mod = importlib.import_module("bank_main")
    mod.Base.metadata.create_all(bind=mod.engine)
    return mod


@pytest.fixture()
def bank_db(bank):
    """A fresh session on the throwaway ledger; every row created by a test is removed afterwards."""
    db = bank.SessionLocal()
    try:
        yield db
    finally:
        db.rollback()
        db.query(bank.Transaction).delete()
        db.query(bank.Account).delete()
        db.commit()
        db.close()


def pytest_report_header(config):
    return [f"AwaazOnboard tests | backend={BACKEND} | bank ledger={_BANK_DB}"]
