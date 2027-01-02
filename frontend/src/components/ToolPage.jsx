import { SectionHeader } from "./SectionPage.jsx";
import Button from "./ui/Button.jsx";
import { Actions } from "./ui/Layout.jsx";
import "./ToolPage.css";

// The tool-page template (docs/design-system/components/ToolPage.md): a Decisions tool
// (Strategy, Forecasts, Reliability and Maintainability prediction) is its section header,
// then whatever chooses the view (a mode switch, the tabs, a "From:" line), the tool's card
// (its inputs, then Calculate), the answer, then its saved list. One gap between each.
//
//   <ToolPage section="strategy" title="Failure finding" purpose="…" help={TOOL.help}>
//     <Card>…inputs… <RunButton …/> …answer…</Card>
//     <SavedOfKind …/>
//   </ToolPage>
//
// section, title, purpose, help, actions, menu: SectionHeader's. className: beside "app tool-page".
export default function ToolPage({ section, title, purpose, help, actions, menu, className, children }) {
  return (
    <div className={"app tool-page" + (className ? ` ${className}` : "")}>
      <SectionHeader section={section} title={title} purpose={purpose} help={help} actions={actions} menu={menu} />
      {children}
    </div>
  );
}

// The run verb, everywhere a tool works out an answer from its inputs.
export const RUN_WORD = "Calculate";
export const RUN_BUSY = "Calculating…";
export const RUN_AGAIN = "Calculate again";

// The words on a run button: "Calculating…" while it runs, "Calculate again" once the
// inputs changed since the answer on show, else "Calculate".
export function runLabel({ busy = false, stale = false } = {}) {
  return busy ? RUN_BUSY : stale ? RUN_AGAIN : RUN_WORD;
}

// A tool's one run button: at the end of its inputs, on the left, on a row of its own,
// with why it's greyed beside it (`reason`, shown while it can't run). `type="submit"`
// inside a form. `children` (optional) sit after it on the row (a Cancel while it runs).
export function RunButton({ busy = false, stale = false, disabled = false, reason = null, onClick, type = "button",
                            className, children, ...rest }) {
  return (
    <Actions className={"tool-run" + (className ? ` ${className}` : "")}>
      <Button type={type} onClick={onClick} disabled={busy || disabled || !!reason} reason={busy ? null : reason} {...rest}>
        {runLabel({ busy, stale })}
      </Button>
      {children}
    </Actions>
  );
}
