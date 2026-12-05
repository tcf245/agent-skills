# Bespoke Expressive Grammar Reference

Distilled from [gemini-frontend-design](https://github.com/google-gemini/demolab/tree/main/skills/gemini-frontend-design). Use this grammar for brand, showcase, or creative pages, blog feature pages, event or travel guides, portfolios, creative demos, or when Eric asks for a richer or colourful look. Never borrow Apple Quiet Gallery or Google M3 Tonal token values, font stacks, or motion curves here.

## 1. Tailored Palette & Tokens

- **Derive from the subject:** Draw color, contrast, and rhythm from the subject's real materials, environment, and audience rather than generic templates. Honor explicit mood requests wholeheartedly.
- **Multi-hue spectrum:** Explore bold chromatic color-blocking, deep roast/forest/ink/marine darks, cool architectural stone or silver, sunlit pastels, or crisp gallery light. Use hue-shifted gradients instead of grey linear blends.
- **Ban generic defaults:** Never fall back to warm-beige/cream with terracotta/rust or dark-grey/slate with neon-purple glow unless the brief explicitly requests them.
- **Tokens & contrast:** Declare page background, secondary surface, primary ink, muted ink, hairline, and deliberate accent tokens in `:root`. Every text/UI pair must still meet the Floor contrast (`>= 4.5:1` normal text, `>= 3:1` large text and UI controls).

## 2. Opening Screen & Hero Composition

- **Match opening screen to format:**
  - Utility tools, dashboards, analytics consoles, documentation, news front pages, blogs, directories, and resumes open **directly into live content** (masthead, workspace, or story grid) with zero marketing hero banner.
  - Brand, product, storefront, event, travel, portfolio, and feature pages may earn a bold hero bleeding seamlessly to `y = 0` behind a compact single-line borderless header (with a noticeably stronger brand title/wordmark). Keep scrolled fixed headers visually separated from content.
- **Four hero spatial directions** (adapt or combine freely):
  1. **Centred big stage:** Wide centred display `<h1>` (`70%–92%` width, optionally setting an inline visual tile or cutout inside the line) over a wide (`80%–100%`) interactive workbench or preview above the fold.
  2. **Full-bleed fluid canvas:** Edge-to-edge (`width: 100%`, `min-height: 100dvh`) photography or interactive canvas from `top: 0` with display type and CTA placed in a high-contrast clearing.
  3. **Layered `z-index` overlap:** Monumental display lettering spanning edge-to-edge behind a central cutout subject or sculptural object, with crisp title and CTA anchored along the lower horizon.
  4. **Poster composition:** Oversized, tightly stacked poster typography commanding the screen over chromatic color-blocking, painterly edge gradients, or corner-to-corner diagonal tension.
- **Ban the 50/50 split hero:** Never trap `<h1>` + paragraph + CTA + stat strip inside a half-width left column beside a right-hand media box.
- **Hero copy discipline:** Pair `<h1>` with at most 1–2 short supporting lines (`<= 25` words) and one clear primary action; never append a 3–4 column KPI/spec strip to the bottom of the hero. Sustain the same palette conviction and varied pacing all the way to the footer.

## 3. Typography Discipline

- **Font families (`<= 2`):** Use 1 versatile sans family across weights or a deliberate 2-font pairing. Never add a 3rd monospace family for prices, timers, counts, or distances; use `font-variant-numeric: tabular-nums` on the body font (except in code, docs, or terminal tools).
- **Body size scale (`<= 3`):** Lock at most 3 distinct body text sizes below the hero (e.g., heading, body, small/caption; a 4th compact step is permitted only when a dense dashboard or multi-column table is requested). Hero `<h1>` and navbar brand wordmark are exempt from this count.
- **Legibility & rhythm:** Keep nothing `< 13px` (`0.8125rem`) above the fold. Render all body paragraphs and bullet/numbered lists at the same body size (`>= 16px`, `<= 65ch` measure). Use sentence case for UI labels and table headers, and tighten display tracking (`-0.02em` to `-0.05em`).

## 4. Content-Driven Motion

- **Curve & timing:** Use `140–240ms cubic-bezier(0.22, 1, 0.36, 1)` for interactive transitions (never `ease-in` or `transition: all`).
- **Properties:** Animate `transform` and `opacity` only (plus `clip-path` only when needed for reveal framing; never animate layout properties).
- **Resilience:** Keep scrolling native and immediate on tools, directories, and reading views. Keep headlines visibly rendered at rest (never stuck at `opacity: 0`), avoid idle bobbing loops, and disable animations/transitions under `@media (prefers-reduced-motion: reduce)`.

## 5. Patterns to Avoid (Extending the Floor)

These rules extend—without duplicating—the Non-Negotiable Floor slop ban in [SKILL.md](../SKILL.md):

- **No decorative chips or hero strips:** Start sections directly with `<h1>` or `<h2>` (never `.eyebrow`/`.kicker` labels or decorative non-interactive badges/chips/pills of any shape above headings, over images, or inside cards), and omit hero bottom KPI/metadata strips.
- **No button walls:** Give content sections at most one primary CTA button. For mode, size, filter, or view choices, use non-button controls (`<select>`, tabs, radios, switches, or segmented toggles) rather than clusters of bordered buttons.
- **No decorative numbering or fake telemetry:** Never prefix headings with `01`, `02`, `[ 01 / 04 ]`, or Roman numerals unless steps are a genuine sequence, and omit synthetic `"LIVE"` dots, `"SCROLL"` cues, or rotated edge labels.
- **Direct copy:** Lead headings with user benefits rather than raw specs, keep headlines whole without `<br><em>` italic splits, cut filler (*"seamless"*, *"elevate"*, *"reimagined"*), and avoid em-dashes or spaced en-dashes in generated copy.
