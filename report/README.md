# FYP-II final report (LaTeX)

FAST-NUCES Development template (`fast-nuces-bs.cls`), same format as the FYP-I report.

- Compile on Overleaf (pdfLaTeX, default) or locally: `pdflatex thesis && bibtex thesis && pdflatex thesis && pdflatex thesis`.
- Chapters: `sections/`. Diagrams are TikZ source in `figures/` (no image files except the FAST logo).
- Chapter 5 (`sections/chapter5.tex`) is the deepfake-defence chapter; `docs/REPORT_CHAPTER_DRAFT.md` was its draft (superseded).
- Test numbers in Chapter 4 (unit checks 15/15, Whisper liveness 29/30 and 0/30 replays) come from scratch checks run against this code on 2026-12-02; the scripts were not added to the repo (no test suite, per CLAUDE.md).
