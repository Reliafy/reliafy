// The logic behind ChoiceChips (components/ui/ChoiceChips.jsx), kept apart so
// it's tested without a browser.

// Where an arrow key goes from chip `i` of `n`: the next or previous one,
// round the ends; null for any other key.
export function chipStep(i, key, n) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[key];
  if (!step || n < 1) return null;
  return (i + step + n) % n;
}

// The value a click on `picked` gives: it, or "" (none) when it's chosen
// already and the chips can be cleared.
export const chipPick = (picked, chosen, clearable) => (clearable && picked === chosen ? "" : picked);

// The chip that takes Tab: the chosen one, else the first.
export const chipTabStop = (options, value) => Math.max(0, options.findIndex((o) => o.value === value));

// The same moves for SegmentedControl and ChoiceTile, whose options can be
// disabled: from option `i`, the next or previous one that isn't, round the
// ends; null for any other key or when none can be reached.
export function choiceStep(options, i, key) {
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[key];
  const n = options.length;
  if (!step || n < 1) return null;
  for (let k = 1; k <= n; k += 1) {
    const j = (((i + step * k) % n) + n) % n;
    if (!options[j]?.disabled) return j === i ? null : j;
  }
  return null;
}

// The option that takes Tab: the chosen one, else the first that isn't disabled.
export function choiceTabStop(options, value) {
  const i = options.findIndex((o) => o.value === value && !o.disabled);
  if (i >= 0) return i;
  return Math.max(0, options.findIndex((o) => !o.disabled));
}

// A choice of several (ChoiceTile with `multiple`): ticking adds to the end, so
// the order picked is kept (the first is the primary); unticking removes it.
export const choiceToggle = (values, v) => (values.includes(v) ? values.filter((x) => x !== v) : [...values, v]);
