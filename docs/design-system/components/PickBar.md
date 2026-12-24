# PickBar

What can be done with the rows ticked in a list: how many are ticked, the actions, and **Clear**. It shows only while something is ticked.

`<PickBar count={n} onClear={…}><Button size="sm">Compare 3</Button></PickBar>`

- `count`: how many are ticked. Said as "3 ticked", announced as it changes (`role="status"`). Nothing is drawn at 0.
- `children`: the actions, `Button` `sm`: secondary for changes of equal standing (Assign…, Set the priority…), primary only when there's one thing to do (Compare 3). A compact `Field` with its own **Set** goes here too. A reason the actions wait ("Tick another forecast to compare them.") is one muted `span` before them.
- `onClear`: unticks them all.
- `foot`: for a list longer than the window. The bar sits under the list and stays at the bottom of the window while the list goes past it, so ticking the first row doesn't push the rest down. Without it, it sits where it's put, above the list.

## With it

- The tick box is a `Checkbox` with no label in the row's first cell (`td.lib-pick`), named after its row (`aria-label="Tick #12 Replace the seal"`). The head has one that ticks every row shown, indeterminate when some are.
- Someone who may only read the page gets no tick boxes (`ViewOnly.md`).
- Only rows still in the list are changed: narrowing the list unticks what it hides, so nothing is changed unseen.
- An action that needs a choice opens a `FormModal` whose title says how many ("Assign 3 work orders"). What was done is a `Toast` ("3 work orders now assigned to Sam Lee."), and the rows are unticked.

Source: `frontend/src/components/PickBar.jsx`, `PickBar.css`. Used by Orders, Fleet forecasts (compare) and a fleet forecast's items.
