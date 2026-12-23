// What the Export menu on the Explorer's heading lists on each tab (exports.js does them).
// {id, label} rows, a line, then the one workbook.
export function exportItems({ tasksOn = false, fmeaOn = false, excel = false, parts = false, all = true, name = "" }) {
  const own = tasksOn ? [
    { id: "mt-csv", label: "Tasks, one per row (CSV)" },
    { id: "mt-needs", label: "Needs, one per row (CSV)" },
    { id: "mt-tools", label: "Support equipment (CSV)" },
    parts && { id: "parts", label: "Parts list (CSV)" },
  ] : fmeaOn ? [
    { id: "export-csv", label: "FME(C)A worksheet (CSV)" },
    excel && { id: "export-excel", label: "FME(C)A worksheet (Excel)" },
    { id: "print", label: "Print view" },
  ] : [
    { id: "export-csv", label: "RCM worksheet (CSV)" },
  ];
  return [
    name && { heading: true, label: `${name} and everything inside it` },
    ...own,
    all && { separator: true },
    all && { id: "all", label: "Everything, one workbook (Excel)" },
  ].filter(Boolean);
}
