// "If we hold [n]" (#31): the chance a stock runs out, read off a spares
// answer's risk curve as the user types, for the class and fleet forecasts.
import { useEffect, useState } from "react";
import { riskAt, riskText, whatIfText } from "../sparesPlan.js";
import QuantityInput from "./ui/QuantityInput.jsx";

// "If we hold [n]": the chance of running out, from the answer's risk curve.
export default function SparesWhatIf({ curve, unit, over, initial, idPrefix }) {
  const [stock, setStock] = useState(initial ?? "");
  useEffect(() => { setStock(initial ?? ""); }, [initial]);
  const p = riskAt(curve, stock);
  return (
    <p style={{ display: "flex", alignItems: "center", flexWrap: "wrap", gap: "0.4rem" }}>
      <label htmlFor={`${idPrefix}-whatif`}>If we hold</label>
      {/* A sentence with a field in it: the words before name the number. */}
      <QuantityInput id={`${idPrefix}-whatif`} min="0" chars={5} value={stock} onChange={setStock}
                     suffix={unit && unit !== "each" ? unit : null} />
      <span data-testid="spares-whatif">
        {/* The number held is said in the words too: the field's value isn't part of the sentence's text. */}
        {p == null ? "" : <>{whatIfText(stock, p, over, unit)}<b>{riskText(p)}</b>.</>}
      </span>
    </p>
  );
}
