#!/usr/bin/env node
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const VERIFIER = path.join(__dirname, 'verify-html.mjs');
const FIXTURES = path.join(__dirname, 'fixtures');
const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'publish-ui-craft-selftest-'));

function checkStatus(report, vpName, id) {
  const vp = report.viewports?.[vpName];
  const chk = vp?.checks?.find((c) => c.id === id);
  return chk ? chk.status : 'missing';
}

const cases = [
  {
    name: 'good (apple)',
    file: 'good.html',
    args: ['--query', 'grammar=apple'],
    expectExit: 0,
    assert(r) {
      return r.result === 'pass' ? null : `expected result=pass, got ${r.result}`;
    },
  },
  {
    name: 'good (google)',
    file: 'good.html',
    args: ['--query', 'grammar=google'],
    expectExit: 0,
    assert(r) {
      return r.result === 'pass' ? null : `expected result=pass, got ${r.result}`;
    },
  },
  {
    name: 'bad-100vw',
    file: 'bad-100vw.html',
    args: [],
    expectExit: 1,
    assert(r) {
      const st = checkStatus(r, '390x844', 'overflow');
      return st === 'fail' ? null : `expected 390x844 overflow=fail, got ${st}`;
    },
  },
  {
    name: 'bad-contrast',
    file: 'bad-contrast.html',
    args: [],
    expectExit: 1,
    assert(r) {
      const st = checkStatus(r, '1280x800', 'contrast');
      return st === 'fail' ? null : `expected contrast=fail, got ${st}`;
    },
  },
  {
    name: 'bad-font',
    file: 'bad-font.html',
    args: [],
    expectExit: 1,
    assert(r) {
      const st = checkStatus(r, '1280x800', 'fonts');
      return st === 'fail' ? null : `expected fonts=fail, got ${st}`;
    },
  },
  {
    name: 'bad-buttons',
    file: 'bad-buttons.html',
    args: [],
    expectExit: 1,
    assert(r) {
      const t = checkStatus(r, '390x844', 'touch');
      const a = checkStatus(r, '390x844', 'alignment');
      if (t !== 'fail' || a !== 'fail') {
        return `expected 390x844 touch=fail & alignment=fail, got touch=${t}, alignment=${a}`;
      }
      return null;
    },
  },
  {
    name: 'good-details-checklist',
    file: 'good-details-checklist.html',
    args: [],
    expectExit: 0,
    assert(r) {
      return r.result === 'pass' ? null : `expected result=pass, got ${r.result}`;
    },
  },
  {
    name: 'bad-checklist',
    file: 'bad-checklist.html',
    args: [],
    expectExit: 1,
    assert(r) {
      const st = checkStatus(r, '390x844', 'touch');
      return st === 'fail' ? null : `expected 390x844 touch=fail, got ${st}`;
    },
  },
  {
    name: 'bad-a11y',
    file: 'bad-a11y.html',
    args: [],
    expectExit: 1,
    assert(r) {
      const doc = r.document?.status;
      const rm = r['reduced-motion']?.status;
      const l1280 = checkStatus(r, '1280x800', 'labels');
      const l390 = checkStatus(r, '390x844', 'labels');
      if (doc !== 'fail' || rm !== 'fail' || l1280 !== 'fail' || l390 !== 'fail') {
        return `expected document=fail, reduced-motion=fail, labels=fail (both viewports), got document=${doc}, reduced-motion=${rm}, 1280=${l1280}, 390=${l390}`;
      }
      return null;
    },
  },
  {
    name: 'good-bespoke',
    file: 'good-bespoke.html',
    args: ['--query', 'grammar=bespoke'],
    expectExit: 0,
    assert(r) {
      return r.result === 'pass' ? null : `expected result=pass, got ${r.result}`;
    },
  },
];

let failures = 0;
try {
  for (const tc of cases) {
    const target = path.join(FIXTURES, tc.file);
    const res = spawnSync(process.execPath, [VERIFIER, target, ...tc.args, '--json', '--out', tmpDir], {
      encoding: 'utf8',
    });

    if (res.status !== tc.expectExit) {
      failures++;
      console.log(`FAIL ${tc.name}: expected exit ${tc.expectExit}, got ${res.status} (${(res.stderr || '').trim()})`);
      continue;
    }

    let report;
    try {
      report = JSON.parse(res.stdout);
    } catch (err) {
      failures++;
      console.log(`FAIL ${tc.name}: invalid JSON output (${err.message})`);
      continue;
    }

    const reason = tc.assert(report);
    if (reason) {
      failures++;
      console.log(`FAIL ${tc.name}: ${reason}`);
    } else {
      console.log(`PASS ${tc.name}`);
    }
  }
} finally {
  fs.rmSync(tmpDir, { recursive: true, force: true });
}

process.exit(failures > 0 ? 1 : 0);
