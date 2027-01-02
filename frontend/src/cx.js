// Joins class names with a space, leaving out the ones that are empty or not
// set: cx("card", open && "open", className) → "card open".
export default function cx(...names) {
  return names.filter(Boolean).join(" ");
}
