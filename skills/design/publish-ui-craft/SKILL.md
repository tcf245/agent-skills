---
name: publish-ui-craft
description: Use on-demand only when generating, restyling, or reviewing a standalone single-file HTML page (publish_page pages, reports, study cards, tool views, or mocks) using Apple, Google, or Bespoke design grammars and Playwright verification.
type: workflow
triggers:
  - "publish_page"
  - "单页 HTML"
  - "做个页面"
  - "报告页"
  - "mock 页面"
  - "页面验收"
---

# Publish UI Craft

Use this skill on-demand alongside `frontend-design` when generating, restyling, or reviewing standalone single-file HTML pages (`publish_page` outputs, decision reports, study cards, tool views, and mocks). It enforces strict design grammars, the engineering Floor, and Playwright checks for silent font fallback (`FB-058`) and mobile button alignment or label wrapping (`FB-101`).

## Division of Labour with `frontend-design`

- `frontend-design` owns creative concept, subject matter, hero choice, and copy tone.
- `publish-ui-craft` owns grammar choice, `:root` tokens, the Floor, and browser verification.
- For bespoke brand or creative pages, **Bespoke Expressive** is the grammar; `frontend-design` still owns creative concept, subject direction, and copy while `publish-ui-craft` enforces tokens, the Floor, and verification.

## 0. Hard Constraints

- Single-file `<!doctype html>` with inline `<style>` and `<script>` when targeting `publish_page`.
- CSP: external files are blocked except Google Fonts (`fonts.googleapis.com` / `fonts.gstatic.com`).
- Viewports: readable at `390px` (plus `320px` reflow with zero horizontal scroll) and `1280px` (`1280px–1440px` desktop).

## 1. Choose One Grammar (Never Mix)

Which grammar:
- Reading, decision report, comparison, or architectural write-up -> **Apple Quiet Gallery**.
- Interactive tool, study deck, checklist, schedule, or filterable table -> **Google M3 Tonal**.
- Brand, showcase, or creative page, blog feature page, event or travel guide, portfolio, creative demo, or when Eric asks for a richer or colourful look -> **Bespoke Expressive**.

### Apple Quiet Gallery
- **Palette:** `#FFFFFF` <-> `#F5F5F7` (footer `#F5F5F7`), dark bands `#272729` / `#2A2A2C` (`#000000` top bar/media only); ink `#1D1D1F`, muted `#6E6E73`, hairline `#E0E0E0`; single accent `#0066CC` (focus `#0071E3`, dark link `#2997FF`); zero decorative gradients.
- **Typography:** `system-ui, -apple-system, BlinkMacSystemFont, "Inter", "Noto Sans JP", "Noto Sans SC", sans-serif` (if `Inter` renders, tighten body leading `1.47 -> 1.44` and display tracking `-0.01em`); body `17px`; weight ladder `300 / 400 / 600 / 700` (avoid `500`).
- **Surfaces & Radii:** zero UI shadows on cards/buttons (hierarchy via band alternation or `1px #E0E0E0`); cards `18px` radius / `24px` padding; utility buttons `8px`; primary pills & search `9999px`; frosted nav `rgba(245,245,247,0.8)` + `blur(20px)`.
- **Motion:** restrained press `scale(0.96)`, `150ms ease-out`, zero bounce.

### Google M3 Tonal & Expressive
- **Palette:** 5-tier tonal containers (`#F8F9FA` page, `#FFFFFF` lowest, `#F3F5F8` low, `#ECEFF4` default, `#E4E8EE` high, `#DDE2EA` highest); ink `#1F1F1F` / `#444746`, hairline `#C4C7C5`; single accent `#1A73E8` (hover `#0B57D0`) or saturation `<80%`; never `#000000` or AI purple/neon.
- **Typography:** `"Google Sans Flex", "Noto Sans JP", "Noto Sans SC", system-ui, sans-serif` + `"JetBrains Mono"`; M3 roles Display `36–57px`, Headline `24–32px`, Title `14–22px` (`500`), Body `16px/1.5`, Label `12–14px` (`500`).
- **Surfaces & Shape Scale:** `0 / 4 / 8 / 12 / 16 / 20 / 28 / 32 / 48px / 9999px`; concentric rule `outerRadius = innerRadius + padding + borderWidth`.
- **Motion:** spatial (position, scale, corner, tab indicator) uses `cubic-bezier(0.2, 0, 0, 1)` (`250–400ms` enter, `150–200ms` exit); effect (color, opacity) uses `150ms ease-out` with zero overshoot.

### Bespoke Expressive
- **Palette:** derive a tailored multi-hue spectrum from the subject (hue-shifted gradients instead of grey linear blends); declare in `:root` and meet Floor contrast; ban default warm-beige+terracotta and dark-grey+neon-purple looks.
- **Opening Screen:** match format; tools, docs, and dashboards open straight into live content, while brand/showcase pages may earn a bold hero (centred big stage, full-bleed fluid canvas, layered z-index overlap, or poster composition), never a 50/50 split hero.
- **Typography:** `<=2` font families and `<=3` body text sizes (hero `<h1>` and brand wordmark exempt); use `tabular-nums` instead of a 3rd mono family; nothing `<13px` above the fold; prose `<=65ch`.
- **Surfaces & Copy:** lead headings with benefits, keep headlines whole (no `<br><em>` splits), avoid decorative non-interactive chips/badges, and limit content sections to at most one primary CTA button.
- **Motion:** content-driven `140–240ms cubic-bezier(0.22, 1, 0.36, 1)` on `transform` and `opacity` only, disabled under `@media (prefers-reduced-motion: reduce)`.
- **Isolation & Reference:** never borrow Apple or Google token values, font stacks, or motion curves, and Apple/Google pages never take Bespoke palette or hero rules; the Floor (section 2) and verification apply to all three grammars. Full guide: [references/bespoke.md](references/bespoke.md).

## 2. The Non-Negotiable Floor

1. **Tokens first:** declare colors, surfaces, radii, and font stacks in `:root`; no scattered literal colors or fonts. Verify declared webfonts load via `document.fonts` so pages never suffer silent font fallback (`FB-058`).
2. **Ban slop:** no eyebrow labels, `<=15px` tracked uppercase tags, middle-dot meta (`A · B · C`), `LABEL // YEAR`, arrows glued to links, single italic/colored word in headings, card-in-card nesting, colored side stripes on cards (`border-left/right` >= 2px or `box-shadow: inset Npx 0 0`; mark emphasis with a tinted surface, bold title, or one line of accent text instead, `FB-137`), emoji UI icons, purple-blue gradients, or invented metrics.
3. **Typography:** body `>=16px` (`17px` Apple), `max-width: 65ch`, unitless line-height `>=1.4`, no `100–300` weights under `18px`, `tabular-nums` on numbers, `text-wrap: balance` on headings, `text-wrap: pretty` on prose.
4. **Layout:** `html, body { overflow-x: clip; }`, never `100vw`, use `100dvh` instead of `100vh`, `minmax(0, 1fr)` grid tracks, 2x spacing gap before divider lines, `scroll-padding-block-start` on sticky headers.
5. **Interaction & A11y:** native `<button>`/`<a href>`, instant `:focus-visible` (`>=3:1`), contrast `>=4.5:1` (`3:1` large/UI), touch targets `>=44x44px`, peer buttons aligned in rows with short labels (`<=24` chars) kept on one line (`FB-101`), mobile `<input> >=16px`, `@media (hover: hover)`, `overscroll-behavior: contain` on scrollable overlays, IME `isComposing` guard on Enter.
6. **Motion & Resilience:** never `transition: all` or layout animations (`width/height/top/left`); include `@media (prefers-reduced-motion: reduce)`; keep content visible without JS.

## 3. Workflow

`pick grammar -> write tokens in :root -> build -> run verifier -> fix failures -> cold critique (Delete > Use the platform > Reuse > Correct > Add)`

See [references/verify-and-sample.md](references/verify-and-sample.md) for the real-page Playwright sampling script, full manual/automated checklist, and check ID guide.

## 4. Verify (On-Demand Only)

Run verification **only** when creating or modifying an HTML page—never from a global Stop hook or on every reply (`FB-066`/`FB-113`). On macOS, Chromium cannot start inside the Claude Code / `agy` sandbox; run Playwright commands outside the sandbox:

```bash
# First-time setup (installed path; the repo copy is skills/design/publish-ui-craft/scripts)
cd ~/.agents/skills/publish-ui-craft/scripts
npm install && npx playwright install chromium-headless-shell

# Verify a local file or URL (optional --query k=v, --fonts "A,B", --out dir, --json)
# Exit 0 = pass, 1 = a check failed, 2 = usage or browser error. Screenshots and a JSON report land in --out.
node ~/.agents/skills/publish-ui-craft/scripts/verify-html.mjs <file.html|http(s)-url> [--query grammar=google] [--out <dir>] [--json]
```

## 5. Anti-Patterns

- Never mix grammars on one page: Bespoke Expressive never borrows Apple or Google token values, font stacks, or motion curves, and Apple or Google pages never take Bespoke palette or hero rules.
- Never wire `verify-html.mjs` into a global Stop hook or run it when no HTML file was touched.
- Never ignore silent font fallback (`FB-058`) or let mobile peer buttons misalign or wrap short labels (`FB-101`).
- Never use `100vw`, `100vh`, `transition: all`, or fake dashboard metrics.
