/**
 * Deepfake detector (XLSR-SLS) result as returned by the Awaaz backend in `spoof_check`
 * (backend/src/verification/spoof_detector.py → SpoofDetector.score_file).
 *
 * score = log p(real) − log p(fake); the attempt "looks real" when score > threshold.
 * mode "monitor" (default) only reports the score; "enforce" rejects a suspected fake.
 */
export interface SpoofCheck {
  available: boolean;
  mode: "off" | "monitor" | "enforce" | string;
  model?: string;
  score: number | null;
  threshold: number;
  verdict: "real" | "suspected_fake" | "error" | "not_run" | string;
  blocks: boolean;
  latency_ms: number | null;
}

/** pass = looks real · warn = flagged but monitor-only · fail = blocked · idle = not scored. */
export type SpoofTone = "pass" | "warn" | "fail" | "idle";

export interface SpoofView {
  tone: SpoofTone;
  badge: string;        // short status word: Real / Flagged / Blocked / Skipped / Off
  value: string;        // "+2.31" or "—"
  detail: string;       // one-line human explanation
  probability: number;  // model's p(real) in [0, 1] (= sigmoid(score)); 0 when not scored
}

const signed = (x: number) => `${x >= 0 ? "+" : ""}${x.toFixed(2)}`;

/**
 * @param spoof            `spoof_check` from the verify response (absent when the Gatekeeper stopped the attempt)
 * @param gatekeeperPassed whether the Gatekeeper let the audio through (the detector runs only after it)
 */
export function describeSpoof(spoof: SpoofCheck | null | undefined, gatekeeperPassed: boolean): SpoofView {
  const idle = (badge: string, detail: string): SpoofView => ({ tone: "idle", badge, value: "—", detail, probability: 0 });

  if (!gatekeeperPassed) return idle("Skipped", "Not run: the Gatekeeper stopped the attempt first.");
  if (!spoof) return idle("Off", "No deepfake score returned for this attempt.");
  if (spoof.mode === "off") return idle("Off", "Deepfake detector is switched off (AWAAZ_SPOOF_MODE=off).");
  if (!spoof.available) return idle("Off", "Deepfake detector is not loaded (checkpoint missing).");
  if (spoof.verdict === "error" || spoof.score == null) return idle("Error", "The detector could not score this audio.");

  const score = spoof.score;
  const thr = `threshold ${signed(spoof.threshold)}`;
  const probability = 1 / (1 + Math.exp(-score));
  const ms = spoof.latency_ms != null ? ` · ${spoof.latency_ms} ms` : "";

  if (spoof.verdict === "real") {
    return { tone: "pass", badge: "Real", value: signed(score), probability,
      detail: `Looks like real speech (above ${thr}) · ${spoof.mode} mode${ms}` };
  }
  if (spoof.blocks) {
    return { tone: "fail", badge: "Blocked", value: signed(score), probability,
      detail: `Suspected synthetic speech (not above ${thr}). Attempt rejected (enforce mode)${ms}` };
  }
  return { tone: "warn", badge: "Flagged", value: signed(score), probability,
    detail: `Suspected synthetic speech (not above ${thr}). Monitor mode: logged only, decision unchanged${ms}` };
}
