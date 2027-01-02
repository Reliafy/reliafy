// New model's Paste or type box reads the marks "Type it in" teaches, where a time and a flag can carry
// them: 1000+ (still running), <50 or 50- (failed some time before 50, found at the first look) and 3*200
// (three units). A window or a late entry needs columns of its own, so the box says where it does work.
const MARKED = /^(?:(\d+)\*)?(<)?(\d+(?:\.\d+)?|\.\d+)([+-])?$/;
const MOST = 10000; // units, so "1e9*200" isn't written out

const WHERE = "Windows ([400, 450]), late entry and one unit's repeated failures are read by Type it in, under Data › New dataset.";

// The rows of a paste written with marks, from its lines' cells ([{ n, cells }]): [[time, flag]] (0 failed,
// 1 still running, -1 failed before), or null when nothing is marked. Throws with what to write instead.
export function readMarks(lines) {
  const cells = lines.flatMap((l) => l.cells.map((text) => ({ n: l.n, text })));
  const windows = cells.find((c) => /\d/.test(c.text) && /^[[(]|[\])]$|^\w+:$/.test(c.text)) || cells.find((c) => c.text === "|");
  const read = cells.map((c) => ({ ...c, m: MARKED.exec(c.text) }));
  const marked = read.some(({ m }) => m && (m[1] || m[2] || m[4]));
  if (windows && (marked || /^[[(|]/.test(windows.text))) throw new Error(`Line ${windows.n}: this box can't read “${windows.text}”. ${WHERE}`);
  if (!marked) return null;
  const out = [];
  for (const { n, text, m } of read) {
    if (!m || (m[2] && m[4])) {
      throw new Error(`Line ${n}: can't read “${text}”. Write 1000+ for still running at 1000, <50 for failed before 50, 3*200 for three units.`);
    }
    const flag = m[2] || m[4] === "-" ? -1 : m[4] === "+" ? 1 : 0;
    const units = m[1] ? Number(m[1]) : 1;
    if (units < 1) throw new Error(`Line ${n}: “${text}” is no units.`);
    if (out.length + units > MOST) throw new Error(`Line ${n}: “${text}” takes this past 10,000 units. Upload a file with a count column instead.`);
    for (let k = 0; k < units; k += 1) out.push([Number(m[3]), flag]);
  }
  return out;
}
