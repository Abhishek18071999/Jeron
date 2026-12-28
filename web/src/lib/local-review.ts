type Position = {ticker: string; shares: number};
type Point = {date: string; equity: number};

function pairs(text: string, header: string) {
  const lines = text.replace(/^\uFEFF/,"").trim().split(/\r?\n/);
  const rows = lines.map((line,i) => {
    const fields = line.split(",").map(f => f.trim().replace(/^"([^"]*)"$/, "$1"));
    if (fields.length !== 2 || fields.some(f => !f)) throw Error("Invalid row " + (i+1));
    return fields;
  });
  if (rows[0].join(",").toLowerCase() !== header || rows.length < 2)
    throw Error("Expected " + header + " and at least one row.");
  return rows.slice(1);
}

export function reconcile(text: string, positions: Position[]) {
  const broker = new Map<string,number>();
  for (const [raw,qty] of pairs(text,"symbol,quantity")) {
    const symbol = raw.toUpperCase();
    if (!/^[A-Z0-9&.\-]+$/.test(symbol) || broker.has(symbol) || !/^\d+$/.test(qty) ||
        !Number.isSafeInteger(Number(qty))) throw Error("Use unique NSE symbols and whole nonnegative quantities.");
    broker.set(symbol, Number(qty));
  }
  const journal = new Map<string,number>();
  for (const p of positions) journal.set(p.ticker,(journal.get(p.ticker) ?? 0)+p.shares);
  return [...new Set([...broker.keys(), ...journal.keys()])].sort().flatMap(symbol => {
    const actual = broker.get(symbol) ?? 0, recorded = journal.get(symbol) ?? 0;
    return actual === recorded ? [] : [{symbol,actual,recorded,difference:actual-recorded}];
  });
}

function readCloses(text: string) {
  const levels = new Map<string,number>();
  for (const [day,value] of pairs(text,"date,close")) {
    if (!/^\d{4}-\d\d-\d\d$/.test(day) || !Number.isFinite(Date.parse(day)) ||
        new Date(day).toISOString().slice(0,10)!==day || levels.has(day) ||
        !/^\d+(\.\d+)?$/.test(value) || !(Number(value)>0) || !Number.isFinite(Number(value)))
      throw Error("Use unique ISO dates and positive closing levels.");
    levels.set(day,Number(value));
  }
  return levels;
}

export function priceCheck(text:string, candles:{time:string; close:string}[]) {
  const levels=readCloses(text);
  const common=candles.filter(c => levels.has(c.time));
  if (!common.length) throw Error("No common trading dates.");
  const gaps=common.flatMap(c=>{
    const external=levels.get(c.time)!;
    const local=Number(c.close);
    if(!Number.isFinite(local)||local<=0)throw Error("Invalid local price on "+c.time);
    const pct=100*(local-external)/external;
    return Math.abs(pct)>0.5+1e-9 ? [{day:c.time,local,external,pct}] : [];
  });
  return {compared:common.length,onlyFile:levels.size-common.length,onlyChart:candles.length-common.length,gaps};
}

export function benchmark(text: string, points: Point[], split: string) {
  const levels=readCloses(text);
  points.forEach((p,i) => {
    if (!levels.has(p.date)) throw Error("Missing benchmark close for " + p.date);
    if (!(p.equity>0) || !Number.isFinite(p.equity) || (i && points[i-1].date>=p.date))
      throw Error("Invalid strategy history.");
  });
  const boundary=points.findIndex(p=>p.date>=split);
  if (boundary<2) throw Error("Need test and holdout records.");
  return [points.slice(0,boundary),points.slice(boundary-1)].map((period,i)=>{
    const a=period[0], b=period[period.length-1];
    const strategy=100*(b.equity/a.equity-1);
    const index=100*(levels.get(b.date)!/levels.get(a.date)!-1);
    return {phase:i?"Holdout":"Test",from:a.date,to:b.date,strategy,index,spread:strategy-index};
  });
}

const topics = [
  ["Outlook",/\b(guidance|outlook|expect(?:s|ed)?|target(?:s|ed)?|forecast|order book)\b/i],
  ["Investment",/\b(capex|capital expenditure|capacity|expansion|commissioning)\b/i],
  ["Cash and debt",/\b(debt|borrowings?|cash flow|working capital|receivables?|inventory|liquidity)\b/i],
  ["Governance",/\b(related[ -]part(?:y|ies)|qualified opinion|going concern|resignation|contingent liabilities|restatement|material weakness)\b/i],
  ["Profitability",/\b(margins?|ebitda|profitability|pricing pressure|cost inflation)\b/i],
] as const;

export function excerpts(text:string) {
  const lines=text.split(/\r?\n/);
  return topics.map(([topic,re])=>{
    const matches=lines.flatMap((line,i)=>{
      const at=line.search(re);
      if(at<0) return [];
      const start=Math.max(0,at-105),end=Math.min(line.length,at+240);
      return [{line:i+1,text:(start?"…":"")+line.slice(start,end).trim()+(end<line.length?"…":"")}];
    });
    return {topic,count:matches.length,items:matches.slice(0,15)};
  });
}
