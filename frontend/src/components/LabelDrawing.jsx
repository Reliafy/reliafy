import { useMemo } from "react";
import { labelLayout } from "../labels.js";
import { qrPath } from "../qr.js";
import "./Labels.css";

// One label at its true size: the code, the name and what it's called for short. `size`: {w, h} in mm;
// `address`: what the code opens.
export default function LabelDrawing({ label, size, address }) {
  const qr = useMemo(() => qrPath(address), [address]);
  const at = labelLayout(size);
  return (
    <div className={`label-face${at.beside ? "" : " label-face-under"}`}
         style={{ width: `${size.w}mm`, height: `${size.h}mm`, padding: `${at.pad}mm`, gap: `${at.gap}mm`, "--label-type": `${at.name}mm` }}>
      <svg viewBox={`0 0 ${qr.size} ${qr.size}`} role="img" aria-label={`QR code for ${label.name}`} shapeRendering="crispEdges"
           style={{ width: `${at.code}mm`, height: `${at.code}mm` }}><path d={qr.d} /></svg>
      <div className="label-words">
        <strong>{label.name}</strong>
        {label.code && <span>{label.code}</span>}
      </div>
    </div>
  );
}
