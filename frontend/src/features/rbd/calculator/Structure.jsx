// Under a diagram's answer: which block counts most (the importance measures) and the ways through and
// the ways to fail (path and cut sets). Each is one line that says its own answer and opens for the
// rest: a reader with one question met three tables of measures below it. A shared page, which is read
// and printed rather than worked in, shows them open.
import { useState } from "react";
import Fold from "../../../components/ui/Fold.jsx";
import ScrollCue from "../../../components/ui/ScrollCue.jsx";
import ColumnTip from "../../../components/ui/ColumnTip.jsx";
import { formatChanceSig, formatCount, formatNumber, roundSig } from "../../../format.js";
import { importanceHeading, importanceOrder, importanceOutOfDate, mostToGain, reliabilityPct, setsInShort, timeInWords } from "../../../rbdCalcText.js";
import { exactAt } from "./calcInputs.js";

// Which of the two were open: calculating again draws them anew, and one opened to read stays open.
const kept = { importance: false, sets: false };

function Part({ which, title, summary, shared, className = "", children }) {
  const [open, setOpen] = useState(kept[which]);
  if (shared) return <div className={className}><div className="rbd-section-head">{title}</div>{children}</div>;
  return (
    <Fold className={className} title={title} label={which === "sets" ? "Path sets and cut sets" : "Importance"} summary={summary} open={open}
          onToggle={(o) => { kept[which] = o; setOpen(o); }}>
      {children}
    </Fold>
  );
}

// Importance measures to three significant figures ("∞" where a block's worth is unbounded).
const fmtImp = (v) => (v === Infinity ? "∞" : formatNumber(v, { sig: 3 }));

// ``t``: the time in the Running time box, which may be another than the table's.
export function Importance({ result, t, unit, shared, anyTime, idToLabel, onRankAt = null, ranking = false }) {
  const importance = result.importance || {};
  // The block to improve first on top (improvement potential, which criticality ranks the same way);
  // equal ones keep the diagram's order.
  const ids = importanceOrder(importance);
  if (!ids.length) return null;
  const head = importanceHeading(importance, unit, shared, anyTime);
  const at = head ? head.at : formatNumber(importance.time, { sig: 4 });
  // The system's reliability at the time the importances are for.
  const r = importance.time == null ? null
    : importance.reliability ?? exactAt(result.time, result.system.sf, Number(importance.time));
  // The table is at one time; the Evaluate box may say another (a time typed since, or the automatic
  // half-window): say so, with the rerun.
  const off = !shared && !anyTime && importanceOutOfDate(importance.time, t);
  const asked = off ? timeInWords(roundSig(Number(t), 4), unit) : null;
  const gain = importance.improvement_potential || {};
  const most = Math.max(0, ...ids.map((id) => gain[id] || 0));
  return (
    <Part which="importance" shared={shared} className="rbd-importance" title={`Importance${anyTime ? "" : ` at ${at}`}`}
          summary={mostToGain(importance, idToLabel)}>
      {!anyTime && (r != null || head) && (
        <p className="text-muted rbd-importance-why">
          {r != null && `System reliability ${reliabilityPct(r)} there. `}
          {head?.why ? `${head.why.charAt(0).toUpperCase()}${head.why.slice(1)}. ` : ""}The ranking can change with time.
        </p>
      )}
      {off && (
        <div className="rbd-importance-stale" role="status">
          <span>
            <span aria-hidden="true">! </span>
            These are at {at}, not at the {asked} in Running time.
          </span>
          {onRankAt && (
            <button type="button" className="secondary sm" disabled={ranking} onClick={() => onRankAt(Number(t))}>
              {ranking ? "Ranking…" : `Rank at ${asked}`}
            </button>
          )}
        </div>
      )}
      {/* Scrolls sideways on a phone rather than widening the page, as the availability table does. */}
      <ScrollCue className="rbd-avail-imp-scroll rbd-imp-names">
        <table className="table table-numbers">
          <thead>
            <tr>
              <th>Component</th>
              <th>Improvement potential <ColumnTip about="Improvement potential">How much the system&rsquo;s reliability would rise if this block never failed: the most there is to gain from it, the highest first.</ColumnTip></th>
              <th>Criticality <ColumnTip about="Criticality">If the system has failed by this time, the chance that mending this block alone would bring it back. More than one block may have failed by then, or either of two would do, so the column needn&rsquo;t add up to 100%.</ColumnTip></th>
              <th>Birnbaum <ColumnTip about="Birnbaum">How much the system&rsquo;s reliability moves with this block&rsquo;s. The highest is where an improvement counts most.</ColumnTip></th>
              <th>
                Fussell-Vesely{importance.fussell_vesely_basis ? "*" : ""}
                <ColumnTip about="Fussell-Vesely">{`The share of the system's failure probability that involves this block failing${importance.fussell_vesely_basis ? ` (from ${importance.fussell_vesely_basis}; this diagram has too many cut sets to derive them all)` : ""}.`}</ColumnTip>
              </th>
              <th>Risk achievement <ColumnTip about="Risk achievement">How many times more likely the system is to fail if this block has failed (1 means no change). A block every path needs scores 1 ÷ the system&rsquo;s failure probability, the most any can: at 90% reliability that is 10, so several blocks at exactly 10 is expected, not a cap.</ColumnTip></th>
              <th>Risk reduction <ColumnTip about="Risk reduction">How many times less likely the system is to fail if this block never failed.</ColumnTip></th>
              {importance.structural && (
                <th>Structural <ColumnTip about="Structural">From the wiring alone, how often this block decides whether the system works. Needs no failure data.</ColumnTip></th>
              )}
            </tr>
          </thead>
          <tbody>
            {ids.map((id) => (
              <tr key={id}>
                <td>{idToLabel[id] || id}</td>
                <td>
                  <span className="cluster inline-flex flex-nowrap justify-end">
                    {most > 0 && <span className="rbd-sif-bar" style={{ "--share": Math.max(0, gain[id] || 0) / most }} />}
                    {fmtImp(gain[id])}
                  </span>
                </td>
                {/* A share of the system's failures: a percent, as in the fault tree's table. */}
                <td>{importance.criticality?.[id] == null ? "—" : formatChanceSig(importance.criticality[id])}</td>
                <td>{fmtImp(importance.birnbaum?.[id])}</td>
                <td>{fmtImp(importance.fussell_vesely?.[id])}</td>
                <td>{fmtImp(importance.risk_achievement_worth?.[id])}</td>
                <td>{fmtImp(importance.risk_reduction_worth?.[id])}</td>
                {importance.structural && <td>{fmtImp(importance.structural[id])}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollCue>
    </Part>
  );
}

const Sets = ({ title, note, sets }) => (
  <div className="rbd-set">
    <div className="rbd-section-head">{title}{note}</div>
    <ul>{sets.map((s, i) => <li key={i}>{s.join(" · ")}</li>)}</ul>
  </div>
);

export function PathAndCutSets({ structure, shared }) {
  if (!structure) return null;
  const paths = structure.min_path_sets;
  return (
    <Part which="sets" shared={shared} title="Path sets and cut sets" summary={setsInShort(structure)}>
      <div className="cluster items-stretch gap-8">
        <Sets title="Minimal path sets" sets={paths}
              note={structure.n_min_path_sets > paths.length && ` — shortest ${formatCount(paths.length)} of ${formatCount(structure.n_min_path_sets)}`} />
        <Sets title="Minimal cut sets" sets={structure.min_cut_sets}
              note={structure.cut_sets_complete === false && ` — up to ${structure.cut_sets_max_order} blocks (too many to derive them all)`} />
      </div>
    </Part>
  );
}
