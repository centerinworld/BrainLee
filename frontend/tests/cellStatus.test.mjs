import assert from 'node:assert/strict';
import test from 'node:test';
import { cellStatusKey, findCellStatus, parseFinancialPeriod } from '../src/cellStatus.js';

test('parses live annual and quarter period strings', () => {
  assert.deepEqual(parseFinancialPeriod('2025년'), { year: 2025, quarter: 0 });
  assert.deepEqual(parseFinancialPeriod('26년2Q'), { year: 2026, quarter: 2 });
  assert.deepEqual(parseFinancialPeriod('2025Q3'), { year: 2025, quarter: 3 });
});

test('matches 900310 quarter net income using period, not fake year fields', () => {
  const hit = findCellStatus([
    { year: 2025, quarter: 4, report_type: 'CFS', field: 'net_income', status: 'unverifiable' },
  ], { period: '25년4Q' }, 'net_income', 'CFS');
  assert.equal(hit.status, 'unverifiable');
});

test('matches 024890 annual capex and quarter capex aliases', () => {
  const annual = findCellStatus([
    { year: 2025, quarter: 0, report_type: 'CFS', field: 'capex', status: 'exception' },
  ], { period: '2025년' }, 'capex', 'CFS');
  const quarter = findCellStatus([
    { year: 2025, quarter: 4, report_type: 'CFS', field: 'capex_q', status: 'exception' },
  ], { period: '25년4Q' }, 'capex', 'CFS');
  assert.equal(annual.status, 'exception');
  assert.equal(quarter.status, 'exception');
});

test('maps financial table aliases to API fields', () => {
  const key = cellStatusKey({ period: '2025Q3' }, 'op_profit', 'CFS');
  assert.deepEqual(key.fields, ['operating_profit']);
});
