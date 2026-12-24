// The unit a part or a consumable is counted in, as its number wants it: "1 bottle", "24 bottles", "2.5 L". The unit
// is typed by whoever set the part up, so only words known to be English ones take an "s": "kg", "pcs", "ea" and a
// word in another language stay as they are.
const COUNTED = new Set(("bag bar bottle box bucket can carton cartridge case coil crate cylinder drum gallon gram item jar kilogram kit "
  + "length liter litre meter metre pack packet pail pair pallet piece reel roll sachet set sheet spool strip syringe tin tonne tub tube unit").split(" "));

export function partUnit(n, unit) {
  const u = String(unit ?? "").trim();
  if (n === 1 || !COUNTED.has(u.toLowerCase())) return u;
  return `${u}${/x$/i.test(u) ? "es" : "s"}`;
}
