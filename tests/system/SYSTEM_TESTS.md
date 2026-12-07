# End-to-End System Test Cases (manual)

These are the system test cases from report Chapter 4 (Table "End-to-End System Test Cases"),
plus the deepfake checks added with the detector (ST-16 to ST-18). They are run by hand through
the two user interfaces, because they need a microphone, real voices and all five services.

**Before you start**
- All services running: Postgres, Awaaz backend (:8000), bank backend (:8001), console (:3000), bank (:3001).
- Logged in to the console as an agent; at least one enrolled customer that also has a bank account
  (seed: `3333333333333`, Ayesha Siddiqui).
- Keep the Awaaz backend terminal visible: every attempt prints `[GATEKEEPER]` and `[DEEPFAKE]` lines.

Fill in **Result** (Pass / Fail) and **Notes** as you go. Date: ____________  Tester: ____________

| ID | Scenario | Steps | Expected result | Result | Notes |
|----|----------|-------|-----------------|--------|-------|
| ST-01 | Enroll a customer | Console > Voice Enrollment: enter a new CNIC and name, record three takes | Success message; the customer appears in the list | | |
| ST-02 | Duplicate enrollment | Repeat ST-01 with the same CNIC | "This customer is already enrolled" | | |
| ST-03 | Genuine verification | Console > Authenticate: enter the CNIC, speak the shown digits as the enrolled customer | Authenticated; all four cards pass | | |
| ST-04 | Wrong digits (replay) | As the enrolled customer, speak different digits from the ones shown | Rejected with "Liveness FAIL"; logs show stage liveness | | |
| ST-05 | Different speaker | Another person speaks the correct digits | Rejected with "Biometric FAIL"; voice match below 80 % | | |
| ST-06 | Two speakers | Two people speak during the recording | Rejected by the Gatekeeper; deepfake, liveness and voice match shown as skipped | | |
| ST-07 | Silence | Submit a recording with no speech | Rejected by the Gatekeeper with "No human speech detected" | | |
| ST-08 | Unenrolled CNIC | Start verification for a CNIC with no voiceprint | "No voice profile found for this CNIC"; no challenge issued | | |
| ST-09 | FinSecure voice login | Bank: log in by voice with an enrolled CNIC that has a bank account | Dashboard opens with the registered name | | |
| ST-10 | Small transfer | Say "paanch sau rupay Ali ko bhejo" | PKR 500 debited at once with a reference number | | |
| ST-11 | High-value transfer | Say "bees hazaar rupay Ali ko bhejo", then "haan confirm karo" within 120 s | Confirmation requested, then PKR 20,000 debited | | |
| ST-12 | Cancelled transfer | Request a high-value transfer, then say "nahin, mat karo" | Transfer cancelled; balance unchanged | | |
| ST-13 | Impostor command | After login, another person speaks a transfer command | Blocked as a biometric mismatch; no money moved | | |
| ST-14 | Agent isolation | Log in as a second agent; open the enrollment and logs pages | None of the first agent's customers or attempts are visible | | |
| ST-15 | Super administrator view | Log in as the super administrator (`0000000000000`) | All customers and attempts are visible | | |
| ST-16 | Deepfake score shown (monitor) | Repeat ST-03 and ST-09 with the default `AWAAZ_SPOOF_MODE` (monitor) | Console shows a "Deepfake Check" card with a score; the bank dashboard shows "Deepfake check: …"; terminal prints `[DEEPFAKE] … mode=monitor`; decision unchanged | | |
| ST-17 | Cloned voice, monitor mode | Play an AI-cloned clip of the customer saying the shown digits | Card shows "Flagged" (amber) if the score is below −0.88, but the outcome is decided by the other stages only | | |
| ST-18 | Cloned voice, enforce mode | Restart the Awaaz backend with `AWAAZ_SPOOF_MODE=enforce`; repeat ST-17 | If flagged: rejected with "Deepfake Suspected"; liveness and voice match skipped; the bank audit's blocking factor is "Deepfake suspected". Set the mode back to monitor afterwards | | |

> ST-17/ST-18 depend on the clone: the detector misses some clones and wrongly flags some real
> telephone audio (report Section 4.4), which is why monitor is the default.
