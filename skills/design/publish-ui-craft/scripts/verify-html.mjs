#!/usr/bin/env node
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import { chromium } from 'playwright';

const USAGE =
  'Usage: node verify-html.mjs <file.html|http(s)-url> [--out <dir>] [--query k=v]... [--fonts "Family A,Family B"] [--json]';

function parseArgs(argv) {
  const opts = { target: null, out: null, queries: [], fonts: [], json: false };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--json') opts.json = true;
    else if (a === '--out' || a === '--query' || a === '--fonts') {
      if (i + 1 >= argv.length) return { error: `Missing value for ${a}` };
      const val = argv[++i];
      if (a === '--out') opts.out = val;
      else if (a === '--fonts') {
        opts.fonts.push(...val.split(',').map((s) => s.replace(/["']/g, '').trim()).filter(Boolean));
      } else {
        const eq = val.indexOf('=');
        if (eq <= 0) return { error: `Invalid --query "${val}", expected k=v` };
        opts.queries.push([val.slice(0, eq), val.slice(eq + 1)]);
      }
    } else if (a.startsWith('-')) return { error: `Unknown option: ${a}` };
    else if (!opts.target) opts.target = a;
    else return { error: `Unexpected argument: ${a}` };
  }
  return opts.target ? opts : { error: 'Missing <file.html|http(s)-url>' };
}

function resolveTarget(target, queries) {
  const isHttp = /^https?:\/\//i.test(target);
  let url, base, localPath = null;
  if (isHttp) {
    url = new URL(target);
    base = (url.hostname + url.pathname).replace(/[^a-zA-Z0-9._-]+/g, '-').replace(/^-|-$/g, '') || 'page';
  } else {
    localPath = path.resolve(target);
    if (!fs.existsSync(localPath)) return { error: `Input file not found: ${localPath}` };
    url = pathToFileURL(localPath);
    base = path.basename(localPath, path.extname(localPath)) || 'page';
  }
  for (const [k, v] of queries) url.searchParams.set(k, v);
  return { url: url.href, base, localPath, queryStr: queries.map(([k, v]) => `${k}=${v}`).join('&') };
}

function runStaticChecks(source) {
  const offenders = [];
  if (/\b100vw\b/i.test(source)) offenders.push({ selector: 'source', detail: 'uses 100vw (causes horizontal overflow)' });
  if (/\b100vh\b/i.test(source)) offenders.push({ selector: 'source', detail: 'uses 100vh (use 100dvh instead)' });
  if (/transition\s*:\s*all\b/i.test(source)) offenders.push({ selector: 'source', detail: 'uses transition: all' });

  const hasMotion = /\b(transition|animation)\s*:/i.test(source);
  const noReduced = hasMotion && !/prefers-reduced-motion/i.test(source);
  if (offenders.length > 0) {
    if (noReduced) offenders.push({ selector: 'source', detail: 'warn: transition/animation without prefers-reduced-motion' });
    return { id: 'static', status: 'fail', offenders: offenders.slice(0, 5) };
  }
  if (noReduced) {
    return { id: 'static', status: 'warn', offenders: [{ selector: 'source', detail: 'transition/animation used without prefers-reduced-motion' }] };
  }
  return { id: 'static', status: 'pass', offenders: [] };
}

async function runDocumentCheck(page) {
  return page.evaluate(() => {
    const offenders = [];
    const lang = (document.documentElement.getAttribute('lang') || '').trim();
    if (!lang) {
      offenders.push({
        selector: 'html',
        detail: 'missing or empty lang attribute; add e.g. <html lang="en"> for screen readers',
      });
    }

    const titleEl = document.querySelector('head > title');
    const title = (document.title || '').trim();
    if (!title) {
      offenders.push({
        selector: titleEl ? 'head > title' : 'head',
        detail: 'missing or empty <title>; add a descriptive <title> inside <head>',
      });
    }

    const vpMeta = document.querySelector('meta[name="viewport"]');
    const vpContent = vpMeta ? (vpMeta.getAttribute('content') || '').trim() : '';
    if (!vpMeta || !vpContent) {
      offenders.push({
        selector: vpMeta ? 'meta[name="viewport"]' : 'head',
        detail: 'missing <meta name="viewport">; add <meta name="viewport" content="width=device-width, initial-scale=1">',
      });
    } else {
      const directives = new Map();
      for (const part of vpContent.split(/[,;]/)) {
        const trimmed = part.trim();
        if (!trimmed) continue;
        const eq = trimmed.indexOf('=');
        if (eq > 0) {
          directives.set(trimmed.slice(0, eq).trim().toLowerCase(), trimmed.slice(eq + 1).trim().toLowerCase());
        }
      }
      if (directives.get('width') !== 'device-width') {
        offenders.push({
          selector: 'meta[name="viewport"]',
          detail: 'viewport missing width=device-width; set content="width=device-width, initial-scale=1"',
        });
      }
      const userScalable = directives.get('user-scalable');
      if (userScalable === 'no' || userScalable === '0') {
        offenders.push({
          selector: 'meta[name="viewport"]',
          detail: `viewport disables zoom (user-scalable=${userScalable}); remove user-scalable restriction`,
        });
      }
      const maxScaleRaw = directives.get('maximum-scale');
      if (maxScaleRaw !== undefined) {
        const maxScale = Number(maxScaleRaw);
        if (Number.isFinite(maxScale) && maxScale < 2) {
          offenders.push({
            selector: 'meta[name="viewport"]',
            detail: `viewport restricts zoom (maximum-scale=${maxScaleRaw} < 2); raise to >= 2 or remove maximum-scale`,
          });
        }
      }
    }

    return {
      id: 'document',
      status: offenders.length > 0 ? 'fail' : 'pass',
      offenders: offenders.slice(0, 5),
    };
  });
}

async function runReducedMotionCheck(browser, targetUrl) {
  const context = await browser.newContext({
    viewport: { width: 390, height: 844 },
    deviceScaleFactor: 2,
    isMobile: true,
    hasTouch: true,
  });
  try {
    const page = await context.newPage();
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto(targetUrl, { waitUntil: 'load' });
    await page.evaluate(() => document.fonts.ready);
    await page.waitForTimeout(300);

    return await page.evaluate(() => {
      function cssPath(el) {
        if (!el || el === document.documentElement) return 'html';
        if (el === document.body) return 'body';
        const parts = [];
        for (let cur = el; cur && cur.nodeType === 1 && cur !== document.body && cur !== document.documentElement && parts.length < 4; cur = cur.parentElement) {
          if (cur.id) { parts.unshift(`#${cur.id}`); break; }
          let seg = cur.tagName.toLowerCase();
          if (cur.classList.length > 0) seg += `.${cur.classList[0]}`;
          else if (cur.parentElement) {
            const sibs = [...cur.parentElement.children].filter((c) => c.tagName === cur.tagName);
            if (sibs.length > 1) seg += `:nth-of-type(${sibs.indexOf(cur) + 1})`;
          }
          parts.unshift(seg);
        }
        return parts.join(' > ') || el.tagName.toLowerCase();
      }

      const offenders = [];
      for (const anim of document.getAnimations()) {
        if (anim.playState !== 'running') continue;
        const timing = anim.effect && typeof anim.effect.getTiming === 'function' ? anim.effect.getTiming() : null;
        if (!timing) continue;
        const dur = typeof timing.duration === 'number' ? timing.duration : 0;
        const inf = timing.iterations === Infinity;
        if (dur > 200 || inf) {
          const targetEl = anim.effect.target && anim.effect.target.nodeType === 1 ? anim.effect.target : null;
          const reason = inf ? 'infinite iterations' : `duration ${Math.round(dur)}ms > 200ms`;
          offenders.push({
            selector: targetEl ? cssPath(targetEl) : 'document',
            detail: `animation running under reduced motion (${reason}); add @media (prefers-reduced-motion: reduce)`,
          });
        }
      }
      return {
        id: 'reduced-motion',
        status: offenders.length > 0 ? 'fail' : 'pass',
        offenders: offenders.slice(0, 5),
      };
    });
  } finally {
    await context.close();
  }
}

async function runViewportChecks(page, vp, cliFonts) {
  return page.evaluate(
    async ({ vpName, vpWidth, isMobileVp, cliFonts: targetCliFonts }) => {
      await document.fonts.ready;
      const IGNORE_TAGS = new Set(['SCRIPT', 'STYLE', 'NOSCRIPT', 'TITLE', 'TEMPLATE']);
      const GENERIC = new Set(['system-ui', '-apple-system', 'blinkmacsystemfont', 'ui-sans-serif', 'sans-serif', 'serif', 'monospace', 'ui-monospace', 'cursive', 'fantasy', 'emoji', 'math', 'fangsong']);

      function cssPath(el) {
        if (!el || el === document.documentElement) return 'html';
        if (el === document.body) return 'body';
        const parts = [];
        for (let cur = el; cur && cur.nodeType === 1 && cur !== document.body && cur !== document.documentElement && parts.length < 4; cur = cur.parentElement) {
          if (cur.id) { parts.unshift(`#${cur.id}`); break; }
          let seg = cur.tagName.toLowerCase();
          if (cur.classList.length > 0) seg += `.${cur.classList[0]}`;
          else if (cur.parentElement) {
            const sibs = [...cur.parentElement.children].filter((c) => c.tagName === cur.tagName);
            if (sibs.length > 1) seg += `:nth-of-type(${sibs.indexOf(cur) + 1})`;
          }
          parts.unshift(seg);
        }
        return parts.join(' > ') || el.tagName.toLowerCase();
      }

      function isClosedDetailsBody(el) {
        return Boolean(el.closest('details:not([open])') && !el.closest('summary'));
      }

      function isVisible(el) {
        if (isClosedDetailsBody(el)) return false;
        for (let cur = el; cur && cur.nodeType === 1; cur = cur.parentElement) {
          const cs = getComputedStyle(cur);
          if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
        }
        const r = el.getBoundingClientRect();
        return r.width > 0.5 && r.height > 0.5;
      }

      const hasDirectText = (el) => [...el.childNodes].some((n) => n.nodeType === 3 && n.nodeValue.trim().length > 0);
      const domDepth = (el) => { let d = 0; for (let c = el; c; c = c.parentElement) d++; return d; };

      // 1. overflow
      const scrollW = Math.max(document.documentElement.scrollWidth, document.body ? document.body.scrollWidth : 0);
      let overflowCheck = { id: 'overflow', status: 'pass', offenders: [] };
      // Compare with the configured viewport width: on a mobile viewport Chromium widens
      // the layout viewport to fit overflowing content, so innerWidth grows with it.
      const viewW = Math.min(window.innerWidth, vpWidth);
      if (scrollW > viewW) {
        const list = [...document.querySelectorAll('body *')]
          .filter((el) => isVisible(el) && el.getBoundingClientRect().right > viewW + 1)
          .sort((a, b) => domDepth(b) - domDepth(a))
          .slice(0, 5)
          .map((el) => ({ selector: cssPath(el), detail: `scrollWidth ${scrollW} > ${viewW} (right ${Math.round(el.getBoundingClientRect().right)}px)` }));
        if (list.length === 0) list.push({ selector: 'html', detail: `scrollWidth ${scrollW} > ${viewW}` });
        overflowCheck = { id: 'overflow', status: 'fail', offenders: list };
      }

      // 2. fonts
      const fontTargets = [];
      if (targetCliFonts.length > 0) {
        for (const f of targetCliFonts) if (!fontTargets.includes(f)) fontTargets.push(f);
      } else {
        for (const sel of ['body', 'h1', 'h2', 'button']) {
          const el = document.querySelector(sel);
          if (!el) continue;
          const first = getComputedStyle(el).fontFamily.split(',')[0].replace(/["']/g, '').trim();
          if (first && !GENERIC.has(first.toLowerCase()) && !fontTargets.includes(first)) fontTargets.push(first);
        }
      }
      let fontsCheck;
      if (fontTargets.length === 0) {
        fontsCheck = { id: 'fonts', status: 'pass', detail: 'system stack only', offenders: [] };
      } else {
        const faces = [...document.fonts].map((f) => ({ family: f.family.replace(/["']/g, '').trim().toLowerCase(), status: f.status }));
        const offenders = [];
        for (const fam of fontTargets) {
          const matching = faces.filter((f) => f.family === fam.replace(/["']/g, '').trim().toLowerCase());
          if (matching.length === 0) offenders.push({ selector: fam, detail: 'not declared via @font-face; browser will silently fall back' });
          else if (!matching.some((f) => f.status === 'loaded')) {
            offenders.push({ selector: fam, detail: `declared (${matching.length} face(s)) but none loaded (${[...new Set(matching.map((m) => m.status))].join(',')})` });
          }
        }
        fontsCheck = { id: 'fonts', status: offenders.length > 0 ? 'fail' : 'pass', offenders: offenders.slice(0, 5) };
      }

      // 3. contrast
      function parseRgba(str) {
        const m = str && str.match(/rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,/\s]+([\d.]+%?))?\s*\)/i);
        if (!m) return null;
        const a = m[4] === undefined ? 1 : m[4].endsWith('%') ? parseFloat(m[4]) / 100 : parseFloat(m[4]);
        return [parseFloat(m[1]), parseFloat(m[2]), parseFloat(m[3]), Math.max(0, Math.min(1, a))];
      }
      const blend = (fg, bg) => [0, 1, 2].map((i) => fg[i] * fg[3] + bg[i] * (1 - fg[3]));
      const relLum = (rgb) => {
        const [r, g, b] = rgb.map((v) => { const s = v / 255; return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4); });
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      const toHex = (rgb) => '#' + rgb.map((v) => Math.round(v).toString(16).padStart(2, '0')).join('');

      const contrastBad = [];
      let contrastSkipped = 0;
      for (const el of document.querySelectorAll('body *')) {
        if (IGNORE_TAGS.has(el.tagName) || !hasDirectText(el) || !isVisible(el)) continue;
        const chain = [];
        let hasBgImg = false;
        for (let cur = el; cur && cur.nodeType === 1; cur = cur.parentElement) {
          const csCur = getComputedStyle(cur);
          if (csCur.backgroundImage && csCur.backgroundImage !== 'none') { hasBgImg = true; break; }
          chain.unshift(csCur.backgroundColor);
        }
        if (hasBgImg) { contrastSkipped++; continue; }
        let bg = [255, 255, 255];
        for (const s of chain) { const rgba = parseRgba(s); if (rgba && rgba[3] > 0) bg = blend(rgba, bg); }
        const cs = getComputedStyle(el);
        const fgRgba = parseRgba(cs.color);
        if (!fgRgba) continue;
        const fg = blend(fgRgba, bg);
        const l1 = relLum(fg), l2 = relLum(bg);
        const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
        const fs = parseFloat(cs.fontSize), fw = parseInt(cs.fontWeight, 10) || 400;
        const threshold = fs >= 24 || (fs >= 18.66 && fw >= 700) ? 3.0 : 4.5;
        if (ratio < threshold) {
          contrastBad.push({ ratio, selector: cssPath(el), detail: `contrast ${ratio.toFixed(2)}:1 < ${threshold.toFixed(1)}:1 (fg ${toHex(fg)} on bg ${toHex(bg)})` });
        }
      }
      contrastBad.sort((a, b) => a.ratio - b.ratio);
      const contrastCheck = {
        id: 'contrast',
        status: contrastBad.length > 0 ? 'fail' : 'pass',
        ...(contrastSkipped > 0 ? { skipped: contrastSkipped } : {}),
        offenders: contrastBad.slice(0, 5).map(({ selector, detail }) => ({ selector, detail })),
      };

      // 4. clipping & occlusion
      const clipOffenders = [];
      for (const el of document.querySelectorAll('body *')) {
        if (IGNORE_TAGS.has(el.tagName) || !isVisible(el)) continue;
        const cs = getComputedStyle(el);
        if (cs.display === 'inline' || el.clientWidth === 0 || el.clientHeight === 0 || !(el.innerText || '').trim()) continue;
        const clipX = cs.overflowX === 'hidden' || cs.overflowX === 'clip' || cs.textOverflow === 'ellipsis';
        const clipY = cs.overflowY === 'hidden' || cs.overflowY === 'clip';
        if (clipX && el.scrollWidth > el.clientWidth + 1) {
          clipOffenders.push({ selector: cssPath(el), detail: `horizontal clipping: scrollWidth ${el.scrollWidth} > clientWidth ${el.clientWidth}` });
        } else if (clipY && el.scrollHeight > el.clientHeight + 1) {
          clipOffenders.push({ selector: cssPath(el), detail: `vertical clipping: scrollHeight ${el.scrollHeight} > clientHeight ${el.clientHeight}` });
        }
        if (clipOffenders.length >= 5) break;
      }
      if (clipOffenders.length < 5) {
        const textEls = [...document.querySelectorAll('body *')].filter((el) => !IGNORE_TAGS.has(el.tagName) && hasDirectText(el) && isVisible(el) && !isClosedDetailsBody(el));
        const seen = new Set();
        const stepH = window.innerHeight || 800, maxY = document.documentElement.scrollHeight;
        for (let step = 0, y = 0; step < 15 && y < maxY && clipOffenders.length < 5; step++, y += stepH) {
          window.scrollTo(0, y);
          const fixedEls = [...document.querySelectorAll('body *')]
            .filter((fe) => { const p = getComputedStyle(fe).position; return (p === 'fixed' || p === 'sticky') && isVisible(fe); })
            .map((fe) => ({ fe, rect: fe.getBoundingClientRect() }));
          for (const el of textEls) {
            if (seen.has(el)) continue;
            const r = el.getBoundingClientRect(), cx = r.left + r.width / 2, cy = r.top + r.height / 2;
            if (cx < 0 || cx >= window.innerWidth || cy < 0 || cy >= window.innerHeight) continue;
            if (fixedEls.some(({ fe, rect }) => !fe.contains(el) && cx >= rect.left && cx <= rect.right && cy >= rect.top && cy <= rect.bottom)) continue;
            const topEl = document.elementFromPoint(cx, cy);
            if (topEl && topEl !== el && !el.contains(topEl) && !topEl.contains(el)) {
              seen.add(el);
              clipOffenders.push({ selector: cssPath(el), detail: `occluded at (${Math.round(cx)},${Math.round(cy)}) by ${cssPath(topEl)}` });
              if (clipOffenders.length >= 5) break;
            }
          }
        }
        window.scrollTo(0, 0);
      }
      const clippingCheck = { id: 'clipping', status: clipOffenders.length > 0 ? 'fail' : 'pass', offenders: clipOffenders.slice(0, 5) };

      // 5. touch
      function getTouchTarget(el) {
        if (el.tagName !== 'INPUT') return el;
        const type = (el.getAttribute('type') || 'text').trim().toLowerCase();
        if (type !== 'checkbox' && type !== 'radio') return el;
        const label = el.closest('label') || (el.id ? document.querySelector(`label[for="${CSS.escape(el.id)}"]`) : null);
        return label && isVisible(label) ? label : el;
      }

      const touchOffenders = [];
      for (const el of document.querySelectorAll('button, a[href], input:not([type=hidden]), select, textarea, summary, [role=button], [role=tab], [tabindex]:not([tabindex="-1"])')) {
        if (!isVisible(el)) continue;
        if (el.tagName === 'A' && getComputedStyle(el).display === 'inline') {
          const block = el.closest('p, li, td, dd');
          if (block && block.textContent.trim().length > el.textContent.trim().length) continue;
        }
        const target = getTouchTarget(el);
        const r = target.getBoundingClientRect();
        if (r.width < 43.9 || r.height < 43.9) {
          touchOffenders.push({ selector: cssPath(target), detail: `size ${r.width.toFixed(1)}x${r.height.toFixed(1)}px < 44x44px` });
        }
      }
      const touchCheck = { id: 'touch', status: touchOffenders.length > 0 ? (isMobileVp ? 'fail' : 'warn') : 'pass', offenders: touchOffenders.slice(0, 5) };

      // 6. alignment (FB-101)
      const btnLikes = [];
      for (const el of document.querySelectorAll('button, a, [role=button], input[type=submit], input[type=button]')) {
        if (!isVisible(el)) continue;
        const cs = getComputedStyle(el);
        if (el.tagName === 'A') {
          if (!['inline-flex', 'flex', 'block', 'inline-block'].includes(cs.display)) continue;
          const bg = parseRgba(cs.backgroundColor);
          if (!(bg && bg[3] > 0) && !(parseFloat(cs.borderTopWidth) > 0 && cs.borderTopStyle !== 'none')) continue;
        }
        btnLikes.push({ el, rect: el.getBoundingClientRect() });
      }
      const byParent = new Map();
      for (const item of btnLikes) {
        if (!item.el.parentElement) continue;
        if (!byParent.has(item.el.parentElement)) byParent.set(item.el.parentElement, []);
        byParent.get(item.el.parentElement).push(item);
      }
      const alignOffenders = [];
      for (const items of byParent.values()) {
        if (items.length < 2) continue;
        const rows = [];
        for (const item of [...items].sort((a, b) => a.rect.top - b.rect.top)) {
          const row = rows.find((r) => Math.min(r.maxBottom, item.rect.bottom) > Math.max(r.minTop, item.rect.top));
          if (row) { row.items.push(item); row.minTop = Math.min(row.minTop, item.rect.top); row.maxBottom = Math.max(row.maxBottom, item.rect.bottom); }
          else rows.push({ items: [item], minTop: item.rect.top, maxBottom: item.rect.bottom });
        }
        for (const row of rows) {
          if (row.items.length < 2) continue;
          const tops = row.items.map((x) => x.rect.top), heights = row.items.map((x) => x.rect.height);
          const topD = Math.max(...tops) - Math.min(...tops), hD = Math.max(...heights) - Math.min(...heights);
          if (topD > 2 || hD > 2) {
            alignOffenders.push({ selector: cssPath(row.items[0].el), detail: `row misalignment: top delta ${topD.toFixed(1)}px, height delta ${hD.toFixed(1)}px` });
          }
        }
      }
      for (const { el } of btnLikes) {
        if (el.tagName === 'INPUT') continue;
        const label = (el.innerText || el.textContent || '').trim();
        if (label.length === 0 || label.length > 24) continue;
        const range = document.createRange();
        range.selectNodeContents(el);
        const lineTops = [];
        for (const r of [...range.getClientRects()].filter((r) => r.width > 0.5 && r.height > 0.5)) {
          if (!lineTops.some((t) => Math.abs(t - r.top) <= 2)) lineTops.push(r.top);
        }
        if (lineTops.length > 1) {
          alignOffenders.push({ selector: cssPath(el), detail: `button label "${label}" (${label.length} chars) wrapped onto ${lineTops.length} lines` });
        }
      }
      const alignmentCheck = { id: 'alignment', status: alignOffenders.length > 0 ? 'fail' : 'pass', offenders: alignOffenders.slice(0, 5) };
      const checks = [overflowCheck, fontsCheck, contrastCheck, clippingCheck, touchCheck, alignmentCheck];

      // 7. inputs (390x844 only)
      if (isMobileVp) {
        const TEXT_INPUT_TYPES = new Set([
          'text', 'search', 'email', 'url', 'tel', 'password', 'number',
          'date', 'datetime-local', 'month', 'time', 'week',
        ]);
        const inputOffenders = [];
        for (const el of document.querySelectorAll('input, select, textarea')) {
          if (!isVisible(el)) continue;
          if (el.tagName === 'INPUT') {
            const rawType = el.getAttribute('type');
            const type = rawType ? rawType.trim().toLowerCase() : 'text';
            if (!TEXT_INPUT_TYPES.has(type)) continue;
          }
          const fsPx = parseFloat(getComputedStyle(el).fontSize);
          if (fsPx < 16) inputOffenders.push({ selector: cssPath(el), detail: `font-size ${fsPx}px < 16px (triggers iOS zoom)` });
        }
        checks.push({ id: 'inputs', status: inputOffenders.length > 0 ? 'fail' : 'pass', offenders: inputOffenders.slice(0, 5) });
      }

      // 8. labels (both viewports)
      const SKIP_LABEL_TYPES = new Set(['hidden', 'submit', 'button', 'reset', 'image']);
      const labelOffenders = [];
      for (const el of document.querySelectorAll('input, select, textarea')) {
        if (!isVisible(el)) continue;
        const tag = el.tagName.toLowerCase();
        const type = tag === 'input' ? (el.getAttribute('type') || 'text').trim().toLowerCase() : '';
        if (tag === 'input' && SKIP_LABEL_TYPES.has(type)) continue;

        const hasHtmlLabel = Boolean(el.labels && el.labels.length > 0);
        const hasAriaLabel = Boolean((el.getAttribute('aria-label') || '').trim());
        const labelledBy = (el.getAttribute('aria-labelledby') || '').trim();
        const hasAriaLabelledBy = Boolean(
          labelledBy &&
            labelledBy.split(/\s+/).some((id) => {
              const ref = document.getElementById(id);
              return ref && ref.textContent.trim().length > 0;
            }),
        );
        const hasTitle = Boolean((el.getAttribute('title') || '').trim());

        if (!(hasHtmlLabel || hasAriaLabel || hasAriaLabelledBy || hasTitle)) {
          const nameAttr = (el.getAttribute('name') || '').trim();
          const phAttr = (el.getAttribute('placeholder') || '').trim();
          const meta = [
            tag === 'input' ? `type="${type}"` : '',
            nameAttr ? `name="${nameAttr}"` : '',
            phAttr ? `placeholder="${phAttr}"` : '',
          ].filter(Boolean).join(' ');
          labelOffenders.push({
            selector: cssPath(el),
            detail: `unlabelled <${tag}${meta ? ` ${meta}` : ''}>; associate a <label>, aria-label, aria-labelledby, or title`,
          });
        }
      }
      checks.push({ id: 'labels', status: labelOffenders.length > 0 ? 'fail' : 'pass', offenders: labelOffenders.slice(0, 5) });

      return { viewport: vpName, checks };
    },
    { vpName: vp.name, vpWidth: vp.width, isMobileVp: vp.isMobile, cliFonts },
  );
}

function formatHumanSummary(report, files) {
  const lines = [];
  const row = (scope, check) => {
    const first = check.offenders[0]?.detail || check.detail || '';
    const extra = check.offenders[0]?.selector && check.offenders[0].selector !== 'source' ? ` (${check.offenders[0].selector})` : '';
    lines.push(`${scope.padEnd(8)} ${check.id.padEnd(15)} ${check.status.toUpperCase().padEnd(5)} ${first}${extra}`.trimEnd());
  };
  row('static', report.static);
  row('document', report.document);
  row('390x844', report['reduced-motion']);
  for (const vpName of ['1280x800', '390x844']) {
    for (const chk of report.viewports[vpName].checks) row(vpName, chk);
  }
  lines.push('', `RESULT: ${report.result.toUpperCase()}`, `Screenshots: ${files.png1280}, ${files.png390}`, `Report: ${files.reportJson}`);
  return lines.join('\n');
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  if (opts.error) { console.error(`${opts.error}\n${USAGE}`); process.exit(2); }
  const target = resolveTarget(opts.target, opts.queries);
  if (target.error) { console.error(target.error); process.exit(2); }

  const outDir = path.resolve(opts.out || path.join(process.cwd(), 'verify-out', target.base));
  fs.mkdirSync(outDir, { recursive: true });
  const qPart = target.queryStr ? `-${target.queryStr.replace(/[^a-zA-Z0-9._=-]+/g, '_')}` : '';
  const stem = `${target.base}${qPart}`;
  const files = { png1280: path.join(outDir, `${stem}-1280.png`), png390: path.join(outDir, `${stem}-390.png`), reportJson: path.join(outDir, `${stem}.json`) };

  let browser;
  try { browser = await chromium.launch(); }
  catch {
    try { browser = await chromium.launch({ channel: 'chrome' }); }
    catch (err) {
      console.error('Failed to launch Chromium or Chrome.\nRun: npx playwright install chromium-headless-shell (inside skills/design/publish-ui-craft/scripts)\nNote: on macOS, Chromium cannot start inside the Claude Code / agy sandbox; run this command outside it.\nDetails: ' + (err?.message || err));
      process.exit(2);
    }
  }

  try {
    const cfgs = [
      { name: '1280x800', width: 1280, height: 800, dpr: 1, isMobile: false, png: files.png1280 },
      { name: '390x844', width: 390, height: 844, dpr: 2, isMobile: true, png: files.png390 },
    ];
    let staticSource = target.localPath ? fs.readFileSync(target.localPath, 'utf8') : null;
    let documentCheck = null;
    const viewports = {};
    for (const vp of cfgs) {
      const context = await browser.newContext({ viewport: { width: vp.width, height: vp.height }, deviceScaleFactor: vp.dpr, isMobile: vp.isMobile, hasTouch: vp.isMobile, reducedMotion: 'reduce' });
      const page = await context.newPage();
      await page.goto(target.url, { waitUntil: 'load' });
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(300);
      if (staticSource === null) staticSource = await page.content();
      if (documentCheck === null) documentCheck = await runDocumentCheck(page);
      viewports[vp.name] = { checks: (await runViewportChecks(page, vp, opts.fonts)).checks };
      await page.screenshot({ path: vp.png, fullPage: true });
      await context.close();
    }
    const reducedMotionCheck = await runReducedMotionCheck(browser, target.url);
    const staticCheck = runStaticChecks(staticSource || '');
    const anyFail =
      staticCheck.status === 'fail' ||
      documentCheck.status === 'fail' ||
      reducedMotionCheck.status === 'fail' ||
      Object.values(viewports).some((v) => v.checks.some((c) => c.status === 'fail'));
    const report = {
      input: opts.target,
      query: target.queryStr || '',
      generatedBy: 'publish-ui-craft/verify-html.mjs',
      static: staticCheck,
      document: documentCheck,
      'reduced-motion': reducedMotionCheck,
      viewports,
      result: anyFail ? 'fail' : 'pass',
    };
    fs.writeFileSync(files.reportJson, `${JSON.stringify(report, null, 2)}\n`, 'utf8');
    console.log(opts.json ? JSON.stringify(report, null, 2) : formatHumanSummary(report, files));
    process.exit(anyFail ? 1 : 0);
  } finally {
    await browser.close();
  }
}

main().catch((err) => { console.error(err?.stack || String(err)); process.exit(2); });
