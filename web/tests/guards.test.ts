// The cases of cli/tests/safety_cases.json, run against src/lib/guards.ts. cli/tests/test_safety_cases.py
// runs the same table against cli/src/safety.py: both copies of the rules must give the answers it holds.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { IN_USE_SCRIPT, parseInUse, pmSucceeded, stopReason } from '../src/lib/guards.ts';

const cases = JSON.parse(readFileSync(new URL('../../cli/tests/safety_cases.json', import.meta.url), 'utf8'));

/** The answer of this side: the one for both sides, or `web` in a case that the two sides answer differently. */
function expected(c: any, answer: string) {
  const key = 'differs' in c ? 'web' : answer;
  assert.ok(key in c, `the case has no "${key}"`);
  return c[key];
}

// A new section must be run by both test files: this test fails until it is named here.
test('the table holds the sections that this file runs', () => {
  assert.deepEqual(Object.keys(cases).sort(), ['about', 'in_use', 'in_use_script', 'pm', 'stop']);
});

for (const c of cases.pm) {
  test(`pm: ${c.name}`, () => {
    assert.equal(pmSucceeded({ output: c.output, exitCode: c.exit }, c.package), expected(c, 'succeeded'));
  });
}

test('in use: the question', () => {
  assert.equal(IN_USE_SCRIPT, cases.in_use_script);
});

for (const c of cases.in_use) {
  test(`in use: ${c.name}`, () => {
    const found = parseInUse(c.output);
    assert.deepEqual(found && Object.fromEntries(found), expected(c, 'apps'));
  });
}

for (const c of cases.stop) {
  test(`stop: ${c.name}`, () => {
    assert.equal(stopReason(c.message, c.reachable), expected(c, 'stop') ?? '');
  });
}
