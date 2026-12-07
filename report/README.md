# FYP-II final report (LaTeX)

FAST-NUCES Development template (`fast-nuces-bs.cls`), same format as the FYP-I report.

- Compile on Overleaf (pdfLaTeX, default) or locally: `pdflatex thesis && bibtex thesis && pdflatex thesis && pdflatex thesis`.
- Chapters: `sections/`. Diagrams are TikZ source in `figures/` (no image files except the FAST logo).
- The deepfake detector is Section 4.4 (end of `sections/chapter4.tex`). It was a separate Chapter 5 until 2026-12-06; that chapter was folded in and `sections/chapter5.tex` removed.
- The tests behind Chapter 4 are in `tests/` (see `tests/README.md`).
