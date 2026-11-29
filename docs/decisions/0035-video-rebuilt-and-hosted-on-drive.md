# 0035. Demo video rebuilt with the current dashboard; hosted on Google Drive

Status: accepted, 2026-11-29.

## Context

The independent review found that the demo video's dashboard shots (about 0:10–0:22 and 2:13–2:20) dated from before the
live scoreboard fix (ADR 0020): they showed Kalis with missed alerts and the removed median time error row, against the
README's measured "misses none". The video's narration does not cite those numbers. The house YouTube channel then refused
a new upload ("Daily upload limit reached"; its phone verification is under review by Google), and the owner chose Google
Drive for the new file.

## Decision

- `video/assets/dash-dark.png`, `phone-dark.png` (English) and `phone-light.png` (Malay) are captured again from the live
  site once the scoreboard was clean (Kalis 0 missed, 0 false, 0 duplicates), in the same crops as before. Voice tracks,
  captions, scenes and timing are unchanged; `pakej video bina` and `akhir` rebuilt `video/demo.mp4` (152.0 s, -16.5 LUFS,
  -3.2 dBTP, `video/JANA.json`).
- The new file is on the owner's Google Drive with "Anyone with the link" (viewer), checked from outside without signing
  in. README, the submission text and the dashboard's video button link to it; `video/demo.mp4` in the repository is the
  same file. The earlier YouTube upload stays unlisted and is no longer linked.

## Undo

Restore the three assets and `video/demo.mp4` from the previous commit, and point the links back to the YouTube upload.
