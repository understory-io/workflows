// Fixture for test/mocha-reporter.mjs: one of each outcome the report counts.
import assert from 'node:assert/strict';

describe('orders', () => {
  it('passes', () => {});

  it('fails <with> "markup" & such', () => {
    assert.equal(1, 2);
  });

  it.skip('is skipped', () => {});

  describe('refunds', () => {
    it('passes too', () => {});
  });
});
