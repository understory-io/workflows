'use strict';
// A mocha reporter for the test report: mocha's spec output on the console, as
// without it, plus a JUnit file. Mocha takes only one reporter, and the JUnit
// ones on npm replace the console output, so a run with one of them shows
// nothing in its log.
//
//   mocha --reporter <path>/mocha-reporter.cjs --reporter-option output=<file>
//
// Each test file gets a suite, and each test's class is that file relative to
// the directory mocha runs in, as vitest's JUnit has it, or to `root=<dir>`
// when the report should find the file from somewhere else (the repository
// root, when the JUnit is kept outside the project). A failing hook counts
// as a failed test. The file is written when the run ends; a run that never
// starts (a spec that doesn't load) writes none, and the report says so.
//
// It needs no packages of its own: it extends the spec reporter of the mocha
// that loaded it, global or the project's, so the two always match.

const fs = require('node:fs');
const path = require('node:path');

function runningMocha() {
  for (const from of [require.main && require.main.filename, process.argv[1]]) {
    if (!from) continue;
    try {
      return require(require.resolve('mocha', { paths: [path.dirname(fs.realpathSync(from))] }));
    } catch {
      // Not run from mocha's own bin; try the next guess.
    }
  }
  return require('mocha');
}

const Mocha = runningMocha();
const { Spec } = Mocha.reporters;
const {
  EVENT_TEST_PASS = 'pass',
  EVENT_TEST_FAIL = 'fail',
  EVENT_TEST_PENDING = 'pending',
  EVENT_RUN_END = 'end',
} = (Mocha.Runner && Mocha.Runner.constants) || {};

function xml(text) {
  return String(text)
    // XML 1.0 can't carry most control characters, not even escaped.
    .replace(/[^\t\n\r\x20-퟿-�\u{10000}-\u{10FFFF}]/gu, '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

// Mocha runs compiled JavaScript next to its TypeScript, so name the source
// a person edits when there is one.
function sourceFile(file, root) {
  if (!file) return '(no file)';
  const ts = file.replace(/\.(c|m)?js$/, '.$1ts');
  const shown = ts !== file && fs.existsSync(ts) ? ts : file;
  return path.relative(root, shown).split(path.sep).join('/');
}

// The report links a failure to its line when the stack names the test file
// the way the class does, relative to where mocha ran.
function relative(stack, root) {
  const prefix = root + path.sep;
  return stack.split(`file://${prefix}`).join('').split(prefix).join('');
}

function fileOf(runnable) {
  for (let r = runnable; r; r = r.parent) if (r.file) return r.file;
  return '';
}

function titleOf(runnable) {
  const titles = typeof runnable.titlePath === 'function' ? runnable.titlePath() : [runnable.fullTitle()];
  return titles.filter(Boolean).join(' > ');
}

class SpecAndJUnit extends Spec {
  constructor(runner, options = {}) {
    super(runner, options);
    const reporterOptions = options.reporterOption || options.reporterOptions || {};
    const output = reporterOptions.output || process.env.MOCHA_JUNIT_OUTPUT;
    const root = path.resolve(reporterOptions.root || process.cwd());
    if (!output) {
      console.warn('mocha-reporter: no output file (--reporter-option output=<file>), so no JUnit is written');
      return;
    }
    // Keyed by test so a test that fails after passing (a second done(), an
    // error once it finished) is counted once, as failed.
    const cases = new Map();
    // The reporter runs inside mocha's event emit, where a throw would change
    // mocha's exit code, so a problem here only costs the report.
    const guarded = (fn) => (...args) => {
      try {
        fn(...args);
      } catch (e) {
        console.warn(`mocha-reporter: ${e && e.message}`);
      }
    };
    const record = (runnable, status, err) => {
      cases.set(runnable, {
        file: sourceFile(fileOf(runnable), root),
        name: titleOf(runnable),
        secs: (runnable.duration || 0) / 1000,
        status,
        err,
      });
    };
    runner.on(EVENT_TEST_PASS, guarded((test) => record(test, 'passed')));
    runner.on(EVENT_TEST_PENDING, guarded((test) => record(test, 'skipped')));
    runner.on(EVENT_TEST_FAIL, guarded((runnable, err) => record(runnable, 'failed', err)));
    runner.once(EVENT_RUN_END, guarded(() => write(output, [...cases.values()], root)));
  }
}

function write(output, cases, root) {
  const files = new Map();
  for (const c of cases) {
    if (!files.has(c.file)) files.set(c.file, []);
    files.get(c.file).push(c);
  }
  const lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<testsuites name="mocha">'];
  for (const [file, list] of files) {
    const failures = list.filter((c) => c.status === 'failed').length;
    const skipped = list.filter((c) => c.status === 'skipped').length;
    const time = list.reduce((sum, c) => sum + c.secs, 0).toFixed(3);
    lines.push(
      `  <testsuite name="${xml(file)}" tests="${list.length}" failures="${failures}" errors="0" skipped="${skipped}" time="${time}">`,
    );
    for (const c of list) {
      const open = `    <testcase classname="${xml(file)}" name="${xml(c.name)}" time="${c.secs.toFixed(3)}"`;
      if (c.status === 'passed') {
        lines.push(`${open}/>`);
      } else if (c.status === 'skipped') {
        lines.push(`${open}>`, '      <skipped/>', '    </testcase>');
      } else {
        const err = c.err || {};
        const message = String(err.message || err);
        const detail = relative(err.stack && err.stack.includes(message) ? err.stack : `${message}\n${err.stack || ''}`, root);
        lines.push(
          `${open}>`,
          `      <failure message="${xml(message.split('\n')[0])}" type="${xml(err.name || 'Error')}">${xml(detail)}</failure>`,
          '    </testcase>',
        );
      }
    }
    lines.push('  </testsuite>');
  }
  lines.push('</testsuites>', '');
  fs.mkdirSync(path.dirname(path.resolve(output)), { recursive: true });
  fs.writeFileSync(output, lines.join('\n'));
}

module.exports = SpecAndJUnit;
