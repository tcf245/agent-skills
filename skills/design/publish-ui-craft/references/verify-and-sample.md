# Real-Page Sampling & Verification Reference

## A. Real-Page Sampling (Node + Playwright)

Use this snippet to inspect any live or local HTML page before building or restyling. It samples at `1280x800` and `390x844`, walks `document.styleSheets` recursively (including `@layer`, `@media`, and `@supports` blocks while recording unreadable cross-origin sheets), counts leaf text-node typography and spacing/radii/shadows, and presses `Tab` once to inspect `:focus-visible`.

```js
// Run with: node sample.mjs <url-or-file>
import { pathToFileURL } from 'node:url';
import path from 'node:path';
import { chromium } from 'playwright';

const raw = process.argv[2];
if (!raw) {
  console.error('Usage: node sample.mjs <file.html|http(s)-url>');
  process.exit(2);
}
const targetUrl = /^https?:\/\//i.test(raw) ? raw : pathToFileURL(path.resolve(raw)).href;

async function sampleViewport(browser, vp) {
  const context = await browser.newContext({
    viewport: { width: vp.width, height: vp.height },
    deviceScaleFactor: vp.dpr,
    isMobile: vp.isMobile,
    hasTouch: vp.isMobile,
    reducedMotion: 'reduce',
  });
  const page = await context.newPage();
  await page.goto(targetUrl, { waitUntil: 'load' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(300);

  const metrics = await page.evaluate(() => {
    const fonts = [...document.fonts].map((f) => ({
      family: f.family.replace(/["']/g, ''),
      weight: f.weight,
      style: f.style,
      status: f.status,
    }));

    const stacks = {};
    for (const sel of ['body', 'h1', 'h2']) {
      const el = document.querySelector(sel);
      if (el) {
        const cs = getComputedStyle(el);
        stacks[sel] = { fontFamily: cs.fontFamily, fontSize: cs.fontSize, fontWeight: cs.fontWeight, lineHeight: cs.lineHeight };
      }
    }

    const rootVars = {};
    const unreadableSheets = [];
    function walkRules(rules) {
      for (const rule of rules) {
        if (rule.selectorText && rule.selectorText.includes(':root') && rule.style) {
          for (const prop of rule.style) {
            if (prop.startsWith('--')) rootVars[prop] = rule.style.getPropertyValue(prop).trim();
          }
        }
        if (rule.cssRules) walkRules(rule.cssRules);
      }
    }
    for (const sheet of document.styleSheets) {
      try {
        walkRules(sheet.cssRules);
      } catch (err) {
        unreadableSheets.push({ href: sheet.href || '(inline)', reason: 'unreadable', error: err.name });
      }
    }

    const typeFreq = new Map();
    const radiiCounts = new Map();
    const shadowCounts = new Map();
    const spacingCounts = new Map();
    const bump = (map, key) => map.set(key, (map.get(key) || 0) + 1);

    for (const el of document.querySelectorAll('body *')) {
      const cs = getComputedStyle(el);
      const r = el.getBoundingClientRect();
      if (cs.display === 'none' || cs.visibility === 'hidden' || r.width === 0 || r.height === 0) continue;

      const hasDirectText = [...el.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim().length > 0);
      if (hasDirectText) {
        bump(typeFreq, `${cs.fontSize} / w${cs.fontWeight} / lh ${cs.lineHeight}`);
      }
      if (cs.borderRadius !== '0px') bump(radiiCounts, cs.borderRadius);
      if (cs.boxShadow !== 'none') bump(shadowCounts, cs.boxShadow);
      for (const prop of ['gap', 'paddingTop', 'paddingBottom', 'marginBottom']) {
        if (cs[prop] && cs[prop] !== '0px' && cs[prop] !== 'normal') bump(spacingCounts, `${prop}:${cs[prop]}`);
      }
    }

    const sortEntries = (map) => [...map.entries()].sort((a, b) => b[1] - a[1]);
    return {
      overflow: { scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth },
      stacks,
      fonts,
      rootVars,
      unreadableSheets,
      typeScaleFrequency: sortEntries(typeFreq),
      radiiCounts: sortEntries(radiiCounts),
      shadowCounts: sortEntries(shadowCounts),
      spacingCounts: sortEntries(spacingCounts).slice(0, 20),
    };
  });

  await page.keyboard.press('Tab');
  const focusSample = await page.evaluate(() => {
    const el = document.activeElement;
    if (!el || el === document.body) return null;
    const cs = getComputedStyle(el);
    return {
      tag: el.tagName.toLowerCase(),
      text: (el.innerText || el.getAttribute('aria-label') || '').trim().slice(0, 40),
      outline: cs.outline,
      outlineOffset: cs.outlineOffset,
      boxShadow: cs.boxShadow,
    };
  });

  await context.close();
  return { viewport: `${vp.width}x${vp.height}`, metrics, focusSample };
}

const browser = await chromium.launch();
try {
  const desktop = await sampleViewport(browser, { width: 1280, height: 800, dpr: 1, isMobile: false });
  const mobile = await sampleViewport(browser, { width: 390, height: 844, dpr: 2, isMobile: true });
  console.log(JSON.stringify({ url: targetUrl, desktop, mobile }, null, 2));
} finally {
  await browser.close();
}
```

### Evidence Tagging
When reporting sampling findings, tag every claim:
- **Measured:** direct value returned by `page.evaluate()` (e.g., `Measured: body computed font-size is 17px, scrollWidth 390 === innerWidth 390`).
- **Derived:** calculated from measured data (e.g., `Derived: h1/body ratio is 40/17 = 2.35`).
- **Inferred:** design intent or pattern concluded from samples (e.g., `Inferred: zero shadows and #F5F5F7 alternation follow Apple Quiet Gallery`).

## B. Verification Checklist (1280x800 and 390x844)

- **Static CSS/HTML safety (`100vw`, `100vh`, `transition: all`, reduced-motion check)** — Automated (`verify-html.mjs`: `static`).
- **Document metadata (`lang`, `<title>`, valid zoomable `viewport`)** — Automated (`verify-html.mjs`: `document`).
- **Reduced motion (`document.getAnimations()` honours `prefers-reduced-motion: reduce`)** — Automated (`verify-html.mjs`: `reduced-motion`).
- **Zero horizontal overflow at 1280x800 and 390x844 (`scrollWidth <= innerWidth`)** — Automated (`verify-html.mjs`: `overflow`).
- **Webfonts declared and loaded (no silent fallback, FB-058)** — Automated (`verify-html.mjs`: `fonts`).
- **Text contrast >= 4.5:1 (>= 3:1 large text)** — Automated (`verify-html.mjs`: `contrast`).
- **No text clipping or unintended overlap/occlusion** — Automated (`verify-html.mjs`: `clipping`).
- **Interactive touch targets >= 44x44px (inline prose links exempt)** — Automated (`verify-html.mjs`: `touch`, fail at 390, warn at 1280).
- **Peer buttons aligned in rows; short labels <= 24 chars do not wrap (FB-101)** — Automated (`verify-html.mjs`: `alignment`).
- **Mobile `<input>`, `<select>`, `<textarea>` font-size >= 16px (prevents iOS zoom)** — Automated (`verify-html.mjs`: `inputs`, 390 only).
- **Visible form controls have accessible labels (`<label>`, `aria-label`, `aria-labelledby`, or `title`)** — Automated (`verify-html.mjs`: `labels`).
- **Keyboard `:focus-visible` ring visible with >= 3:1 contrast on Tab** — Manual (inspect `focusSample` from sampling snippet).
- **Grammar purity (Apple Quiet Gallery, Google M3 Tonal, OR Bespoke Expressive, never mixed)** — Manual.
- **Copy tone, banned slop (no eyebrow labels, middle-dot meta, card-in-card; side stripes are refused by `publish-page.sh`), and IME `isComposing` guard** — Manual.
- **Cold critique pass (`Delete > Use the platform > Reuse > Correct > Add`)** — Manual.

## C. Running `verify-html.mjs` & Reading Reports

```bash
cd skills/design/publish-ui-craft/scripts
node verify-html.mjs <file.html|http(s)-url> [--out <dir>] [--query k=v]... [--fonts "Family A,Family B"] [--json]
```

- **Outputs:** writes `<base>[-<query>]-1280.png`, `<base>[-<query>]-390.png`, and `<base>[-<query>].json` into `./verify-out/<base>` (or `--out <dir>`). Report JSON contains `{ input, query, generatedBy, static, document, "reduced-motion", viewports, result }` with deterministic ordering and no timestamps.
- **Exit codes:** `0` pass (warnings allowed), `1` any check failed, `2` bad CLI arguments, missing input file, or browser launch failure.
- **macOS sandbox note:** Chromium cannot launch inside the Claude Code / `agy` sandbox; run `npm install`, `npx playwright install chromium-headless-shell`, and `node verify-html.mjs` outside the sandbox.
- **False-positive exclusions:** closed `<details>` content outside `<summary>` is treated as hidden; checkboxes/radios measure their associated `<label>` bounding box for `touch`; `inputs` checks only text-entry controls (`textarea`, `select`, and `input` types `text`, `search`, `email`, `url`, `tel`, `password`, `number`, `date`, `datetime-local`, `month`, `time`, `week`, or missing type); `labels` skips `input` types `hidden`, `submit`, `button`, `reset`, and `image`.

| Check ID | Scope | Pass / Fail / Warn Rule |
|----------|-------|-------------------------|
| `static` | Source HTML | Fail on `100vw`, `100vh` (not `100dvh`/`svh`/`lvh`), or `transition: all`; warn if `transition`/`animation` lacks `prefers-reduced-motion`. |
| `document` | Page (once) | Fail if `<html lang>` is missing/empty, `<title>` is missing/empty, `<meta name="viewport">` is missing/empty, lacks `width=device-width`, sets `user-scalable=no`/`0`, or sets `maximum-scale < 2`. |
| `reduced-motion` | `390x844` (emulated `reduce`) | Re-loads page with `reducedMotion: 'reduce'`, waits ~300ms, and fails if any running `document.getAnimations()` entry has `duration > 200ms` or `iterations === Infinity`. |
| `overflow` | Both viewports | Fail if `documentElement.scrollWidth` or `body.scrollWidth > innerWidth`, listing deepest elements past `innerWidth + 1`. |
| `fonts` | Both viewports | Check `--fonts` or first non-system family of `body`/`h1`/`h2`/`button`; pass if pure system stack or `loaded` in `document.fonts`; fail if missing or unloaded (FB-058). |
| `contrast` | Both viewports | Alpha-composite text and ancestor backgrounds over white (skipping `background-image` ancestors); fail if `< 4.5:1` (`< 3.0:1` for `>= 24px` or `>= 18.66px` bold). |
| `clipping` | Both viewports | Fail if `overflow: hidden/clip` or `ellipsis` clips text (`scrollWidth > clientWidth + 1` or `scrollHeight > clientHeight + 1`), or `elementFromPoint` hits a covering non-fixed/sticky element. |
| `touch` | Both viewports | Interactive elements `< 44x44px` (except inline `<a>` in prose); fail at `390x844`, warn at `1280x800`. |
| `alignment` | Both viewports | Peer buttons in a row with top or height delta `> 2px`, or label `<= 24` chars wrapping `> 1` line box -> fail (FB-101). |
| `inputs` | `390x844` only | `input, select, textarea` with computed `font-size < 16px` -> fail. |
| `labels` | Both viewports | Visible `input` (excluding `hidden`, `submit`, `button`, `reset`, `image`), `select`, or `textarea` without `<label>`, `aria-label`, non-empty `aria-labelledby`, or `title` -> fail. |
