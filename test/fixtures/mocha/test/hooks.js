// Fixture for test/mocha-reporter.mjs: a failing hook stops its tests and
// counts as one failure.
describe('hooks', () => {
  before(() => {
    throw new Error('setup broke');
  });

  it('never runs', () => {});
});
