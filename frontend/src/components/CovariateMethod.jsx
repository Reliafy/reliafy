import { methodLines, methodText } from "../covariateMethod.js";

// How a changing covariate is applied, and what is held at the edge of the model's data, one line per
// block (covariateMethod.js; guideline docs/design-system/components/CovariateMethod.md). The same words
// beside the RBD Calculator's answer and on the Explorer's mission cards: proportional hazards and
// cumulative wear give different answers on the same schedule, so the answer says which it used.
//
//   schedules   the result's covariate_schedules   as   the element each line is ("span" | "p" | "li")
//   className   the line's class (the caller's text style)

export default function CovariateMethod({ schedules, as: Tag = "span", className = undefined }) {
  return methodLines(schedules).map((c) => {
    const { label, words } = methodText(c);
    return <Tag className={className} key={label}><b>{label}:</b> {words}</Tag>;
  });
}
