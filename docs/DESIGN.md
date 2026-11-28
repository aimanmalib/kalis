# Kalis design brief

Read before touching `static/`. Direction set in the dashboard slice; the owner reviews screenshots.

## Context (assumed from the product brief, not from an interview)

- Who: hackathon judges and fleet operations people, on a laptop during judging and on a phone from the submission link.
- Job: see, in seconds, that the same GPS data gives two different sets of alerts, and that Kalis's set matches ground truth.
- Mode: Operate (a live dashboard), with one Persuade moment at the top (the headline and the moving map).

## Direction: a dispatcher's route sheet that is alive

A paper-coloured route sheet of Bengaluru drawn as roads and site outlines, with trucks moving on it in real time. Kalis is
the one colour on the page (signal red); the naive pipeline is drawn in ink, hollow, so the gap between the two is the story.
A truck that goes silent turns into a dashed outline and says since when. No photos, no stock, no glass.

## Tokens

| Token | Light | Dark | Use |
|---|---|---|---|
| `--paper` | #fffcf6 | #0b1010 | page |
| `--ink` | #181818 | #fafafa | text, naive markers |
| `--ink-2` | #57554f | #a9adab | secondary text (4.5:1 or better on paper) |
| `--rule` | #e3e1db | #282c2c | borders, table rules |
| `--soft` | #ffdfd4 | #2d140e | depot fill |
| `--signal` | #ff2f00 | #ff2f00 | Kalis markers, focus, selection, current nav |
| `--signal-ink` | #c42400 | #ff6a47 | Kalis numbers and text (contrast-safe variant) |

Type: Figtree (display and body, 300 to 900), Geist Mono for numbers, times and device ids only. Scale: h1 53.2 px phone /
96 px desktop, h2 26 / 35, h3 22, body 16 / 17.6, small 11 / 12. Spacing unit 8 px, section 65 px, content max 1280 px.

## Components

- Header: SVG mark (a K whose lower arm is the restored segment, in signal red) on the left, four plain links on the right.
  Solid background, no blur, no sticky glass. Under 420 px the language link shows its short code (`BM` / `EN`).
- Hero: kinetic headline (words rise once on load; nothing under reduced motion), one line naming the user (the fleet
  dispatcher), the lede, then one filled signal button (video) and two outlined buttons (pipeline, source); links from
  `config/web.json` `links`, an empty URL hides its button.
- Data path: the five blocks in pipeline order as flat bordered tiles (Kalis tile in a signal border, the naive branch inside
  it under a dashed rule); live figures in Geist Mono; thin ink connectors on desktop; two columns on phones.
- Map frame: one flat bordered panel; status bar (connection, stream counts with the number first, Kalis count in signal ink)
  and legend inside it. Not a card in a card. Site and truck labels take the first clear spot (right, left, then above or
  below); a truck label with no clear spot is hidden, its dot and link stay.
- Comparison: a table (rolling 60-minute window, ADR 0020), naive column in ink, Kalis column in signal ink. Numbers in Geist Mono, tabular, with thousands
  separators. Sticky beside the map on desktop.
- Feed: two-column list on desktop; each item is the alert sentence, then a meta line with the status pill (provisional dashed,
  final solid, Kalis final filled red, withdrawn red) and the event time. A segmented control filters both / Kalis / naive
  (ink fill marks the choice). The first `feed_visible` items (`config/web.json`) show; one outlined button shows the rest.
- Screens of the deployed page: `docs/screens/` (desktop and iPhone 13, light and dark).

## Do not

Purple or indigo gradients, decorative 01/02 numbers, emoji as icons, uppercase eyebrows over headings, grids of identical
cards, glass or animated `backdrop-filter`/`filter: blur`, nearly invisible text, marketing words. Scroll lock (when a menu
appears later) goes on `html`.
