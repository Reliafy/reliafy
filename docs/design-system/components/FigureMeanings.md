# FigureMeanings

"What do these mean?" beside a panel of figures: a text button that opens, in the panel, one line on what each figure is, with "Read the guide" for the rest. The file is `frontend/src/components/FigureMeanings.jsx`; the words are in `frontend/src/figureMeanings.js`.

```jsx
const meanings = useMeanings();
<Panel aside={<MeaningsButton state={meanings} />} …>
  {meanings.open && <Meanings state={meanings} terms={lifeMeanings("weibull")} guide="fit-your-first-model" anchor="reading-the-fit" />}
</Panel>
```

## Rules

- For a panel of several figures a newcomer meets together (a fit's parameters, a repairable model's card). One section's guidance is a `Tip`; a column's is a `ColumnTip`.
- Each line is a general meaning ("The age by which 63% have failed."), never a reading of this result.
- The answer is in the panel, not behind the guide: a shared page has no Help drawer. "Read the guide" opens the drawer at the named section, or the public guide in a new tab where there's no drawer (`openGuide(slug, anchor)` in `HelpButton.jsx`). The section needs an `<a id="…"></a>` above its heading.
- Terms are 12/16 at 600, their words `text-muted`; the button turns to "Hide what these mean" while open, with `aria-expanded`.
