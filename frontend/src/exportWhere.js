// Where each task of an export is, from the row it was taken from down: {paths, of}. Pure: tested in
// lsaExports.test.js.
//   paths  Map(position id → "Skid › Pump set 1"), the Position of the RCM and FME(C)A sheet taken from the
//          same row (rcmImport.js positionRcmRows), so the files join on it
//   of     what a figure for a year is of: "one FT-90 fuel skid" on a product's design, else the row's name
const STEP = " › ";

export const figuresFor = (name, design) => (design ? `one ${name}` : name || "");

// From the tree: every row with `at` above it, by its parents.
export function whereFromTree(rows, at, design = false) {
  const paths = new Map();
  const path = (key) => {
    if (paths.has(key)) return paths.get(key);
    const r = rows?.get(key);
    if (!r) return null;
    const up = key === at ? "" : r.parent != null ? path(r.parent) : null;
    const said = up == null ? null : up ? `${up}${STEP}${r.ref?.name || ""}` : r.ref?.name || "";
    paths.set(key, said);
    return said;
  };
  for (const [key, r] of rows || []) if (r.type === "pos" || r.type === "loc") path(key);
  for (const [key, said] of paths) if (said == null) paths.delete(key);
  return { paths, of: figuresFor(rows?.get(at)?.ref?.name, design) };
}

// From the RCM read of the row and what's inside it ({positions: [{id, name, depth}]}, as the tree lists them).
export function whereFromSheet(sheet, design = false) {
  const paths = new Map();
  const way = [];
  for (const p of sheet?.positions || []) {
    way.length = p.depth || 0;
    way.push(p.name);
    paths.set(p.id, way.join(STEP));
  }
  return { paths, of: figuresFor(sheet?.positions?.[0]?.name, design) };
}
