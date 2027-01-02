import { Children } from "react";

// Whether the note has anything to show: conditional children such as
// `{a && "…"}{b && "…"}` that all came out false, null or "" are no note, so an empty
// warning box never appears.
export function hasNote(children) {
  return Children.toArray(children).some((c) => !(typeof c === "string" && c.trim() === ""));
}
