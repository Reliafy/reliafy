// A fleet forecast's periods by their real dates, from its start date
// (``forecast.start_date``, ISO): the chart's labels, the years table and the
// parts window name the months they cover, so a forecast that starts on
// 1 Jul 2027 reads "Jul 2027 – Jun 2028", never "Year 1 (months 1–12)" as if
// it started today. Months, quarters and years step by calendar months from
// the start day; days and weeks by days. A period with no calendar length
// ("cycles") has no dates: the helpers give null and callers keep numbers.

const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTHS = { month: 1, quarter: 3, year: 12 };
const DAYS = { day: 1, week: 7 };

// The period label's step: { months } or { days }, or null.
export function periodStep(label) {
  const key = String(label || "").trim().toLowerCase().replace(/s$/, "");
  if (MONTHS[key]) return { months: MONTHS[key] };
  if (DAYS[key]) return { days: DAYS[key] };
  return null;
}

const parse = (iso) => {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(iso || ""));
  return m ? { y: +m[1], m: +m[2] - 1, d: +m[3] } : null;
};

// The first day of period ``k`` (0-based) as a UTC Date, or null.
export function periodStart(startIso, label, k) {
  const s = parse(startIso);
  const step = periodStep(label);
  if (!s || !step) return null;
  if (step.days) return new Date(Date.UTC(s.y, s.m, s.d + step.days * k));
  const months = s.m + step.months * k;
  // The same day of the month, or the month's last day when it has fewer (31 Jan → 28 Feb).
  const last = new Date(Date.UTC(s.y, months + 1, 0)).getUTCDate();
  return new Date(Date.UTC(s.y, months, Math.min(s.d, last)));
}

const dayText = (dt, year = true) => `${dt.getUTCDate()} ${MON[dt.getUTCMonth()]}${year ? ` ${dt.getUTCFullYear()}` : ""}`;
const monthText = (dt) => `${MON[dt.getUTCMonth()]} ${dt.getUTCFullYear()}`;
const dayBefore = (dt) => new Date(dt.getTime() - 86400000);

// Periods ``from``–``to`` (1-based, inclusive) as dates: "Jul 2027 – Jun 2028"
// for whole months from the 1st, "Jul 2027" for one, else "6 Dec 2026 – 5 Dec
// 2027". Null without dates.
export function periodRange(startIso, label, from, to = from) {
  const a = periodStart(startIso, label, from - 1);
  const next = periodStart(startIso, label, to);
  if (!a || !next) return null;
  const b = dayBefore(next);
  const step = periodStep(label);
  if (step.months && a.getUTCDate() === 1) {
    const first = monthText(a);
    const lastMonth = monthText(b);
    return first === lastMonth ? first : `${first} – ${lastMonth}`;
  }
  if (a.getTime() === b.getTime()) return dayText(a);
  return `${dayText(a, a.getUTCFullYear() !== b.getUTCFullYear())} – ${dayText(b)}`;
}

// The chart's label for each period: "Jul 2027", "Jul – Sep 2027" for a quarter from
// the 1st, else the period's first day ("6 Dec"; with its year when it changes, and
// whenever the same day and month came earlier, so every label is different: the
// chart's axis is by category, and two periods with one label would share a bar).
// Null without dates (the chart keeps 1, 2, 3 …).
export function periodLabels(startIso, label, n) {
  const step = periodStep(label);
  if (!parse(startIso) || !step || !n) return null;
  const seen = new Set();
  return Array.from({ length: n }, (_, k) => {
    const a = periodStart(startIso, label, k);
    if (step.months === 1 && a.getUTCDate() === 1) return monthText(a);
    if (step.months && a.getUTCDate() === 1) return periodRange(startIso, label, k + 1);
    const prev = k > 0 ? periodStart(startIso, label, k - 1) : null;
    const short = dayText(a, false);
    const year = k === 0 || prev.getUTCFullYear() !== a.getUTCFullYear() || seen.has(short);
    seen.add(short);
    return dayText(a, year);
  });
}

// A period of several months as its tick: a whole year "2027–28" (its months go in the axis title), or
// "2027" from January; a quarter "Jul–Sep" over "2027". Written in full on one line, ten of them printed
// over each other on a phone. { tick, year }: ``year`` the months of a whole year not from January.
const SPAN_RE = /^(\w{3}) (\d{4}) – (\w{3}) (\d{4})$/;
function spanTick(label) {
  const m = SPAN_RE.exec(label);
  if (!m) return null;
  const [, from, y1, to, y2] = m;
  const months = (Number(y2) - Number(y1)) * 12 + MON.indexOf(to) - MON.indexOf(from) + 1;
  if (months === 12) return y1 === y2 ? { tick: y1 } : { tick: `${y1}–${y2.slice(2)}`, year: `${from} to ${to}` };
  return { tick: y1 === y2 ? `${from}–${to}<br>${y1}` : `${from} ${y1} –<br>${to} ${y2}` };
}

// A whole year of the horizon by its short name, for a narrow table: { name: "2027–28", months: "Jul to Jun" };
// null for one that isn't twelve whole months from the 1st.
export function shortYear(range) {
  const t = spanTick(range || "");
  return t && !t.tick.includes("<br>") ? { name: t.tick, months: t.year || null } : null;
}

// The chart's axis for those labels: about a dozen of them, and four on a phone, where twelve ran
// into each other (plotTheme.js thins a list of ticks there; a category axis ignores nticks).
export function periodAxis(labels, title) {
  const step = Math.max(1, Math.ceil(labels.length / 12));
  const shown = labels.filter((_, i) => i % step === 0);
  const year = spanTick(shown[0] || "")?.year;
  return { type: "category", title: { text: year ? `${title}, ${year}` : title }, automargin: true,
    tickmode: "array", tickvals: shown,
    // The year on a line of its own: "22 Dec 2026" ran into the next label.
    ticktext: shown.map((l) => spanTick(l)?.tick || l.replace(/^(\d+ \w+) (\d{4})$/, "$1<br>$2")) };
}

// The forecast's horizon in a label: "next 12 months" from today, "12 months
// from 1 Jul 2027" from a later start (``today`` an ISO day).
export function horizonWords(forecast, today) {
  const label = forecast?.period_label || "periods";
  const n = forecast?.periods;
  const word = String(label).replace(/s$/, "");
  const horizon = `${n} ${Number(n) === 1 ? word : label}`;
  const s = parse(forecast?.start_date);
  const later = s && typeof today === "string" && forecast.start_date > today;
  return later ? `${horizon} from ${dayText(new Date(Date.UTC(s.y, s.m, s.d)))}` : `next ${horizon}`;
}

// A year row's detail: "Jul 2027 – Jun 2028", with ", part year" when it is
// short; "months 1–12" when the periods have no dates.
export function yearDetail(forecast, y) {
  const label = forecast?.period_label || "periods";
  const word = String(label).replace(/s$/, "");
  const dates = periodRange(forecast?.start_date, label, y.from_period, y.to_period);
  return `${dates || `${word}s ${y.from_period}–${y.to_period}`}${y.complete ? "" : ", part year"}`;
}

// Why a typed period label can't be used, or null: a period is a word (days,
// weeks, months, quarters, years, or a unit of use such as cycles), never a
// date or a number. A date typed there once read "Usage per 6 Dec 2026".
export const PERIOD_LABEL_RE = /^[A-Za-z][A-Za-z -]{0,23}$/;
export function periodLabelError(label) {
  const t = String(label ?? "").trim();
  if (!t) return "Type a period: days, weeks, months, quarters or years";
  return PERIOD_LABEL_RE.test(t) ? null : "A period is a word such as months or weeks, not a date or a number";
}

// Periods ``from``–``to`` (1-based, inclusive) as ISO days, first and last:
// ["2027-07-01", "2027-07-31"], or null without dates. For a CSV.
export function periodBounds(startIso, label, from, to = from) {
  const a = periodStart(startIso, label, from - 1);
  const next = periodStart(startIso, label, to);
  if (!a || !next) return null;
  return [a.toISOString().slice(0, 10), dayBefore(next).toISOString().slice(0, 10)];
}
