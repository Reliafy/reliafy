import { formatCell } from "../format.js";

// Compact preview of the first rows of the uploaded CSV. ``types`` (column →
// a word such as "integer" or "text") puts each column's type under its name.
export default function PreviewTable({ columns, rows, types = null, className = "" }) {
  if (!rows?.length) return null;
  return (
    <div className={"preview-wrap" + (className ? " " + className : "")}>
      <table className="table table-sticky">
        <thead>
          <tr>
            {columns.map((c) => (
              <th key={c}>
                {c}
                {types?.[c] && <span className="pv-type text-muted xs">{types[c]}</span>}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((cell, j) => {
                // Rounded for reading; the stored value on hover.
                const shown = formatCell(cell);
                return <td key={j} title={cell != null && shown !== String(cell) ? String(cell) : undefined}>{shown}</td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
