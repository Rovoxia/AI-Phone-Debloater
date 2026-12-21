// The cases of cli/tests/safety_cases.json, run against src/lib/guards.ts. cli/tests/test_safety_cases.py
// runs the same table against cli/src/safety.py: both copies of the rules must give the answers it holds.
// The two rules of guards.ts that safety.py lacks are run at the end, on cases of their own.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import { IN_USE_SCRIPT, isPackageName, ownSnapshot, parseInUse, pmSucceeded, stopReason } from '../src/lib/guards.ts';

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

// The rule for a package name is the bridge's (PACKAGE_RE in cli/src/bridge_server.py), not one of
// cli/src/safety.py, so the table does not hold it. The engine's rule is stricter: it refuses "com..a".
test('package name: text of letters, digits, dots and underscores', () => {
  for (const name of ['com.example.app_1.Two', 'android', 'com..a']) assert.equal(isPackageName(name), true, name);
  for (const name of ['com.a;id', 'com.a b', 'com.a\n', '$(id)', '-f', '', 'a\u00e9b']) {
    assert.equal(isPackageName(name), false, JSON.stringify(name));
  }
  // Each character up to U+FFFF at the start, inside and at the end of a name: only a letter, a digit, the dot
  // and the underscore of ASCII pass. A character that the class gained shows here, also one that the pattern
  // takes at one end only, and a class of the letters of every script fails on 'a\u00e9b' above as well.
  for (let code = 0; code < 0x10000; code += 1) {
    const ch = String.fromCharCode(code);
    const passes = /[a-zA-Z0-9._]/.test(ch);
    for (const name of [`${ch}ab`, `a${ch}b`, `ab${ch}`]) assert.equal(isPackageName(name), passes, JSON.stringify(name));
  }
  // An entry of a snapshot in browser storage can be a value that is no text.
  for (const value of [['com.a'], 123, null]) assert.equal(isPackageName(value), false, JSON.stringify(value));
});

// Whether a snapshot is of the open phone is a rule of the web app, so the table does not hold it either.
const OPEN = { serial: '192.168.1.20:5555', model: 'Pixel 8', hardwareSerial: 'HW1' };
const AWAY = '192.168.1.30:5555';

test('own snapshot: with a hardware serial on both sides, those and the models decide', () => {
  // The same phone at another address: the one case in which the question of the older rule is no longer asked.
  assert.deepEqual(ownSnapshot({ ...OPEN, serial: AWAY }, OPEN, false), { own: true, theirs: 'HW1', mine: 'HW1' });
  // Another phone that got this phone's address, and a phone of another model that reports the same serial
  // number: the older rule asked nothing about either.
  assert.deepEqual(ownSnapshot({ ...OPEN, hardwareSerial: 'HW2' }, OPEN, false), { own: false, theirs: 'HW2', mine: 'HW1' });
  assert.deepEqual(ownSnapshot({ ...OPEN, model: 'Pixel 7' }, OPEN, false), { own: false, theirs: 'HW1', mine: 'HW1' });
});

test("own snapshot: in every other case adb's serials decide alone", () => {
  const here = { own: true, theirs: OPEN.serial, mine: OPEN.serial };
  const elsewhere = { own: false, theirs: AWAY, mine: OPEN.serial };
  // A snapshot without a hardware serial: one of an older version, or taken over WebUSB. The models are not compared.
  for (const hardwareSerial of [undefined, '']) {
    assert.deepEqual(ownSnapshot({ ...OPEN, hardwareSerial, model: 'Pixel 7' }, OPEN, false), here);
    assert.deepEqual(ownSnapshot({ ...OPEN, hardwareSerial, serial: AWAY }, OPEN, false), elsewhere);
  }
  // An open phone without one: an older bridge, WebUSB, a phone that names no serial number.
  const plain = { serial: OPEN.serial, model: OPEN.model };
  assert.deepEqual(ownSnapshot({ ...OPEN, hardwareSerial: 'HW2' }, plain, false), here);
  assert.deepEqual(ownSnapshot({ ...OPEN, serial: AWAY }, plain, false), elsewhere);
  // An emulator: others of its image can report its hardware serial.
  assert.deepEqual(ownSnapshot({ ...OPEN, hardwareSerial: 'HW2' }, OPEN, true), here);
  assert.deepEqual(ownSnapshot({ ...OPEN, serial: AWAY }, OPEN, true), elsewhere);
  // A snapshot that names no serial is not this phone's, and the page asks nothing about it: `theirs` is ''.
  assert.deepEqual(ownSnapshot({ serial: '', model: 'Pixel 8' }, OPEN, false), { own: false, theirs: '', mine: OPEN.serial });
});
