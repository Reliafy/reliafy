import Fold from "./ui/Fold.jsx";
import "./NoMaximumNotice.css";
import Callout from "./ui/Callout.jsx";

// A fit whose likelihood has no finite maximum (#230): the data don't pin the
// model down, so the numbers on the page aren't estimates. SurPyval 0.23
// recognises it for univariate (offset) fits, regression and accelerated-life
// fits; the backend sends { message, suggestion, detail } as
// result.no_finite_maximum. Shown above everything else on the result, so no
// use-level extrapolation or bound appears without it.
export default function NoMaximumNotice({ notice, style }) {
  if (!notice) return null;
  return (
    <Callout tone="warning" role="alert" title="No finite maximum." className="no-max-notice" style={style}>
      <p>
        {notice.message}
        {notice.suggestion && <> {notice.suggestion}</>}
      </p>
      {notice.detail && (
        <Fold className="no-max-detail" title="What SurPyval reported">
          <p>{notice.detail}</p>
        </Fold>
      )}
    </Callout>
  );
}
