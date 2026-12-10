// tests/reporters/progress.js
//
// TP3: one line that says how far along the suite is, rewritten in place,
// with every failure named the moment it happens. The list reporter stays
// available with E2E_REPORTER=list (run_tests.py --verbose).
//
// This reporter is observability only: it never touches the exit code or
// results.json, which still come from Playwright and the json reporter.
// Every print is wrapped so a reporter bug cannot hide a result.

class ProgressReporter {
  constructor() {
    this.total = 0;
    this.done = 0;
    this.failed = 0;
    this.flaky = 0;
    this.skipped = 0;
    this.start = Date.now();
    this.tty = Boolean(process.stdout.isTTY);
    this.lastBucket = -1;
  }

  _elapsed() {
    const s = Math.floor((Date.now() - this.start) / 1000);
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
  }

  _line() {
    const pct = this.total ? Math.floor((this.done / this.total) * 100) : 0;
    return `E2E  ${this.done}/${this.total}  ${pct}%  elapsed ${this._elapsed()}  failed ${this.failed}`;
  }

  _print(text, newline) {
    try {
      if (this.tty) {
        process.stdout.write('\r\x1b[2K' + text + (newline ? '\n' : ''));
      } else if (newline) {
        process.stdout.write(text + '\n');
      }
    } catch (e) { /* never let printing break the run */ }
  }

  onBegin(config, suite) {
    try {
      this.total = suite.allTests().length;
      this._print(this._line(), !this.tty);
    } catch (e) { /* ignore */ }
  }

  onTestEnd(test, result) {
    try {
      // onTestEnd fires once per attempt; count a test once, on its final
      // attempt: a pass, a skip, or the last retry.
      const final = result.status === 'passed' || result.status === 'skipped'
        || result.retry >= test.retries;
      if (!final) return;
      this.done += 1;
      const outcome = test.outcome();
      if (outcome === 'unexpected') {
        this.failed += 1;
        const loc = `${test.location.file.split('/').pop()}:${test.location.line}`;
        const project = test.parent && test.parent.project() ? test.parent.project().name : '';
        this._print(`  ✗ ${project} › ${loc} › ${test.title}`, true);
      } else if (outcome === 'flaky') {
        this.flaky += 1;
      } else if (outcome === 'skipped') {
        this.skipped += 1;
      }
      if (this.tty) {
        this._print(this._line(), false);
      } else {
        const bucket = this.total ? Math.floor((this.done * 10) / this.total) : 0;
        if (bucket !== this.lastBucket || this.done === this.total) {
          this.lastBucket = bucket;
          this._print(this._line(), true);
        }
      }
    } catch (e) { /* ignore */ }
  }

  onEnd(result) {
    try {
      const passed = this.done - this.failed - this.flaky - this.skipped;
      const parts = [`${passed} passed`];
      if (this.failed) parts.push(`${this.failed} failed`);
      if (this.flaky) parts.push(`${this.flaky} flaky`);
      if (this.skipped) parts.push(`${this.skipped} skipped`);
      this._print(`E2E  ${this.done}/${this.total}  ${parts.join(', ')}  (${this._elapsed()})`, true);
    } catch (e) { /* ignore */ }
  }

  printsToStdio() { return true; }
}

module.exports = ProgressReporter;
