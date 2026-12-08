// Runs .github/actions/test-report/mocha-reporter.cjs under a real mocha:
//   node test/mocha-reporter.mjs <dir holding node_modules/mocha> <junit output>
// against test/fixtures/mocha, and checks that mocha's own console output and
// exit code are unchanged and the JUnit holds each outcome once, by file.

import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { spawnSync } from 'node:child_process';

const [mochaDir, output] = process.argv.slice(2).map((p) => path.resolve(p));
const reporter = path.resolve('.github/actions/test-report/mocha-reporter.cjs');
const fixture = path.resolve('test/fixtures/mocha');
const bin = path.join(mochaDir, 'node_modules/.bin/mocha');
const version = JSON.parse(fs.readFileSync(path.join(mochaDir, 'node_modules/mocha/package.json'))).version;

function run(...args) {
  return spawnSync(bin, ['--no-color', ...args], { cwd: fixture, encoding: 'utf8', env: { ...process.env, NO_COLOR: '1' } });
}

const plain = run();
fs.rmSync(output, { force: true });
const ours = run('--reporter', reporter, '--reporter-option', `output=${output}`);

// The console stays mocha's spec output, timings aside.
const timeless = (s) => s.replace(/ \(\d+ms\)/g, '').replace(/passing \(\d+m?s\)/, 'passing');
assert.equal(timeless(ours.stdout), timeless(plain.stdout), 'console output changed');
assert.match(ours.stdout, /✔ passes/);
// mocha exits with the number of failures.
assert.equal(plain.status, 2, plain.stdout + plain.stderr);
assert.equal(ours.status, plain.status, ours.stderr);

const junit = fs.readFileSync(output, 'utf8');
const cases = [...junit.matchAll(/<testcase classname="([^"]*)" name="([^"]*)" time="[\d.]+"(\/>|>\s*<(\w+))/g)].map(
  ([, file, name, , child]) => `${file} | ${name} | ${child ?? 'passed'}`,
);
assert.deepEqual(cases.sort(), [
  'test/hooks.js | hooks &gt; &quot;before all&quot; hook for &quot;never runs&quot; | failure',
  'test/orders.ts | orders &gt; fails &lt;with&gt; &quot;markup&quot; &amp; such | failure',
  'test/orders.ts | orders &gt; is skipped | skipped',
  'test/orders.ts | orders &gt; passes | passed',
  'test/orders.ts | orders &gt; refunds &gt; passes too | passed',
]);
assert.match(junit, /<testsuite name="test\/orders.ts" tests="4" failures="1" errors="0" skipped="1"/);
// The failure carries the assertion and a stack relative to the project, so
// the report can put it on its line.
assert.match(junit, /<failure message="Expected values to be strictly equal:" type="AssertionError">/);
assert.match(junit, /at Context\.&lt;anonymous&gt; \(test\/orders\.js:8:12\)/);
assert.doesNotMatch(junit, new RegExp(fixture.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')));

// root=<dir> names the files relative to it instead of the working directory.
const rooted = path.join(path.dirname(output), 'rooted.xml');
run('--reporter', reporter, '--reporter-option', `output=${rooted}`, '--reporter-option', `root=${path.resolve('test')}`);
assert.match(fs.readFileSync(rooted, 'utf8'), /classname="fixtures\/mocha\/test\/orders.ts"/);

// No output option: the console is unchanged and nothing is written.
const none = run('--reporter', reporter);
assert.equal(timeless(none.stdout), timeless(plain.stdout));
assert.equal(none.status, plain.status);
assert.match(none.stderr, /no output file/);

console.log(`ok: mocha ${version}, ${cases.length} cases`);
