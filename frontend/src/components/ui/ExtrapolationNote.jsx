import Callout from "./Callout.jsx";

// The one warning that an answer lies outside the data behind it (the words
// come from extrapolation.js). A warning Callout: amber, with "!" so the tone
// isn't colour alone. Renders nothing without words.
export default function ExtrapolationNote({ words, className = "" }) {
  if (!words) return null;
  return (
    <Callout tone="warning" role="note" className={`extrapolation-note${className ? ` ${className}` : ""}`}>
      <span className="sr-only">Extrapolation: </span>
      {words}
    </Callout>
  );
}
