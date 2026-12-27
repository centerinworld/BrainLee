export const STATUS_FIELD_ALIASES = {
  revenue: ['revenue'],
  op_profit: ['operating_profit'],
  operating_profit: ['operating_profit'],
  net_income: ['net_income'],
  assets: ['total_assets'],
  liabilities: ['total_liabilities'],
  equity: ['total_equity'],
  total_assets: ['total_assets'],
  total_liabilities: ['total_liabilities'],
  total_equity: ['total_equity'],
  operating_cf: ['operating_cf'],
  investing_cf: ['investing_cf'],
  financing_cf: ['financing_cf'],
  capex: ['capex_q', 'capex'],
  capex_q: ['capex_q', 'capex'],
};

export function parseFinancialPeriod(period) {
  const text = String(period || '').trim();
  let m = text.match(/^(\d{4})년(?:\s*([1-4])Q)?$/i);
  if (m) return { year: Number(m[1]), quarter: m[2] ? Number(m[2]) : 0 };
  m = text.match(/^(\d{2})년\s*([1-4])Q$/i);
  if (m) return { year: 2000 + Number(m[1]), quarter: Number(m[2]) };
  m = text.match(/^(\d{4})Q([1-4])$/i);
  if (m) return { year: Number(m[1]), quarter: Number(m[2]) };
  return { year: 0, quarter: 0 };
}

export function cellStatusKey(cell, field, reportType) {
  const period = parseFinancialPeriod(cell?.period);
  return {
    year: period.year,
    quarter: period.quarter,
    report_type: reportType,
    fields: STATUS_FIELD_ALIASES[field] || [field],
  };
}

export function findCellStatus(statuses, cell, field, reportType) {
  const key = cellStatusKey(cell, field, reportType);
  return (statuses || []).find((s) => (
    Number(s.year) === key.year && Number(s.quarter || 0) === key.quarter &&
    s.report_type === key.report_type && key.fields.includes(s.field)
  ));
}
