export type Candidate = {
  symbol:string; sector:string|null; period:string|null; financial:boolean|null;
  sales:number|null; earnings:number|null; margin_change:number|null; conversion:number|null;
  cash_year:string|null; roe:number|null; leverage:number|null; peers:number;
  median_sales:number|null; reason:string|null; warnings:string[];
};

export function category(r:Candidate) {
  if (r.warnings.length) return "Warnings";
  if (r.reason || r.sales === null || r.earnings === null) return "Incomplete";
  if (r.sales > 0 && r.earnings > 0) return "Growing";
  return "Other";
}

export function selectRows(rows:Candidate[], group:string, sector:string, search:string, lead:boolean) {
  return rows.filter(r => (!group || category(r) === group) && (!sector || r.sector === sector)
    && r.symbol.toUpperCase().includes(search.trim().toUpperCase())
    && (!lead || (r.sales !== null && r.median_sales !== null && r.sales > r.median_sales)));
}
