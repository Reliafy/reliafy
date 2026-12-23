import { Checkbox, TextInput } from "./ui/Controls.jsx";
import Field from "./ui/Field.jsx";
// Covariate selection for proportional-hazards models. Two modes:
//   - simple: tick CSV columns to use as covariates (Z)
//   - advanced: write a formula (e.g. "load + speed + site")
// The two are mutually exclusive. ``folded``: inside a disclosure that already
// names them, so no heading or rule of its own. ``units``/``onSetUnit`` (optional, #265)
// give each ticked covariate a unit ("°C", "kN"), shown with its calculator
// input and coefficient; ``isText(column)`` (optional) says which hold names, with no unit to ask for.
export default function Covariates({
  columns,
  selected,
  onToggle,
  advanced,
  onSetAdvanced,
  formula,
  onSetFormula,
  disabledColumns,
  units,
  onSetUnit,
  folded = false,
  isText = null,
}) {
  // A name (a supplier, a site) has no unit to ask for.
  const measured = selected.filter((col) => !isText?.(col));
  const isMapped = (col) => !!disabledColumns && disabledColumns.has(col);
  return (
    <div className={"cov" + (folded ? " cov-folded" : "")}>
      <div className="cov-head">
        {!folded && <span className="map-group-title-text">Covariates (optional)</span>}
        <Checkbox
          className="cov-adv-toggle"
          checked={advanced}
          onChange={(e) => onSetAdvanced(e.target.checked)}
          label="Advanced formula"
        />
      </div>

      <p className="cov-hint text-muted sm">
        Add covariates to fit a regression model (proportional-hazards or
        accelerated-failure-time). Leave empty to fit a plain distribution. A
        text column (a site, a supplier) is compared as groups, each against
        the first in A–Z order, which the results name as the base level.
      </p>

      {advanced ? (
        <Field className="cov-formula" label="Formula" help={<>
          A formula over your columns: + adds a column, load:speed lets two
          act together. Text columns are compared as groups automatically.{" "}
          <a
            href="https://matthewwardrop.github.io/formulaic/"
            target="_blank"
            rel="noreferrer"
          >
            Formula syntax
          </a>
        </>}>
          <TextInput
            placeholder="e.g. load + speed + site"
            value={formula}
            onChange={(e) => onSetFormula(e.target.value)}
          />
        </Field>
      ) : (
        <div className="cluster items-stretch">
          {/* The time, status and count columns are never covariates (#291). */}
          {columns.filter((col) => !isMapped(col)).map((col) => (
            <Checkbox
              key={col}
              className={"cov-chip" + (selected.includes(col) ? " on" : "")}
              checked={selected.includes(col)}
              onChange={() => onToggle(col)}
              label={col}
            />
          ))}
        </div>
      )}
      {!advanced && onSetUnit && measured.length > 0 && (
        <div className="cov-units">
          <span className="map-help text-muted xs">Units (optional) — shown with each covariate's input and coefficient.</span>
          {measured.map((col) => (
            <Field key={col} label={col}>
              <TextInput
                maxLength={24}
                placeholder="e.g. °C"
                value={(units || {})[col] || ""}
                onChange={(e) => onSetUnit(col, e.target.value)}
              />
            </Field>
          ))}
        </div>
      )}
    </div>
  );
}
