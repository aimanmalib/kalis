# 0033. Live score in the first screen of the dashboard

Status: accepted, 2026-11-29.

## Context

Judges open the live dashboard first. On a 1440 × 900 desktop and on an iPhone 13 the first screen showed only the headline,
the user sentence and the links; the map and the scoreboard that make "two answers" visible started about 1,000 px down. The
hero links also hid "Watch the video" because the video link was empty until the video was published.

## Decision

- A small score card sits right after the headline: false alerts that need a manual check, missed alerts and duplicates let
  through, naive against Kalis. Its rows use the same `data-m` keys as the full table, so the existing renderer fills both
  from the same metrics; no new code path and no new numbers.
- On screens 1024 px and wider the hero becomes two columns and the card stands to the right of the text. Below that the card
  follows the headline, so it is inside the first screen of an iPhone 13.
- Its two labels are new keys in `config/i18n/en.json` and `ms.json`. The video link in `config/web.json` is the published
  YouTube video, so the hero's first button is "Watch the video".
- Checked before deploy on a local instance fed by `tools/replay.py`: Chromium 1440 light and dark, WebKit iPhone 13 light and
  dark, WebKit 320 px; no horizontal scroll, no console errors, card bottom at 552 px on the iPhone.
- The README images (`docs/images/dashboard.gif`, `dashboard-desktop.png`, `dashboard-iphone.png`), the full-page captures in
  `docs/screens/` and the two dashboard images in the deck (`deck/img/dashboard-dark.png`, `deck/img/iphone-pair.png`) are
  captured again from the live site after the deploy. The old ones dated from before the scoreboard fix of ADR 0020 and still
  showed Kalis with missed alerts and the removed median time error row. `tools/deck_img.py` crops the phone screenshot at
  the new positions of the score card and the map. Slide 9 drops a next step that was already done (the real starter kit
  message shape) for the one the README lists (a ready transform with a field map per device family).
- The About page still said the roles ran on our server and that the Condense install had not been done. Its pipeline
  paragraph (`about.pipeline`, English and Malay) now names the five blocks in the Condense workspace and where judges find
  them, and `about.ai` says an AI coding session installed the pipeline on the owner's instruction, as the README does.

## Undo

Remove the `aside.hero-score` block from `static/html/live.html`, the "live score" block from `static/app.css` and the two
keys; empty the video link; deploy again (or `deploy/deploy.sh --rollback`).
