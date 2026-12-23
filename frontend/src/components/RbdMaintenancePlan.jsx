import { useEffect, useId, useRef, useState } from "react";
import Fold from "./ui/Fold.jsx";
import { Link } from "react-router-dom";
import { CloseIcon } from "./icons.jsx";
import InputGroup, { Addon } from "./ui/InputGroup.jsx";
import QuantityInput from "./ui/QuantityInput.jsx";
import { unitAbbr } from "./rbdModelText.js";
import { costLabel, workspaceCurrency } from "../money.js";
import {
  PENDING_WORDS, RESTORATIONS, TASKS, costText, dutyText, dutyWords, fmt, hasDuty, intervalBasis, operatingAllowed, parseCost,
  parseDuty, parseNumber, parsePercent, percentText, planColumns, planCounts, planRows, rowProblems, schedule, setCrewPriority, setDuty,
  setGroup, setInterval, setIntervalBasis, setScheduleField, setTask, sharedTest, taskLabel, taskOf, basisUnit, calendarNote,
  withTaskBasis,
} from "../rbdMaintenancePlan.js";
import { goneText, mergeTreeData, setTreeSetting, treeRowProblems, treeTaskPath } from "../rbdTreePlan.js";
import { packagePath } from "../maintenanceOrders.js";
import "../views/Maintenance.css";
import "./RbdMaintenancePlan.css";
import { Select, TextInput } from "./ui/Controls.jsx";
import EmptyState from "./ui/EmptyState.jsx";
import { InlineError } from "./ui/Callout.jsx";
import ColumnTip from "./ui/ColumnTip.jsx";
import IconButton from "./ui/IconButton.jsx";
import Button from "./ui/Button.jsx";
import Field from "./ui/Field.jsx";

// The Maintenance plan of a repairable RBD (D5: the one place its planned work is edited): a table
// under the canvas, the diagram kept in view, one row per block with its duty, its task, how often,
// how long it takes, what it costs, what it restores, its maintenance group and (with limited
// crews) its place in the crew queue, each edited where it stands. Selecting blocks on the canvas
// shows just their rows. The block dialog shows a summary with "Edit in the plan".
//
//   nodes, unit        the diagram's nodes and time unit
//   crews              limited repair crews are set (the crew column shows)
//   groupNames         the maintenance groups in use (the group field suggests them)
//   selected           ids of the component blocks selected on the canvas (Show only them narrows
//                      the table to them; it opens on every block)
//   onChange(id, data) a block's new data      onShowAll()  clear the selection
//   onCrewsAndGroups() open Crews and groups…  onClose()
//   tree               the diagram's plan read from the tree (rbdTreePlan.js; null: none): a block
//                      standing for a position shows its position's task, read only, with "Edit in
//                      the tree"; only the RBD's own settings for it are edited here
//   onTreeLink(e, path)  a link to the tree was followed (the Explorer's pane asks first when unsaved)
//   onTestEvery(n)     give every block a proof test at this interval (a safety function's plan; null: not one)
//   onChooseAges()     open the Design tab, which chooses a replacement age from what the job takes and costs
//   onExpand()         expand the diagram's sub-system blocks into their own blocks (a promise of the
//                      notes to show): a repairable diagram can't take sub-systems, and the tasks on
//                      the positions inside them reach the plan only as blocks of their own
export default function RbdMaintenancePlan({ nodes, unit = "", crews = false, groupNames = [], selected = [],
                                             onChange, onShowAll, onCrewsAndGroups, onClose, tree = null,
                                             onTreeLink = null, onExpand = null, onTestEvery = null, onChooseAges = null }) {
  const all = planRows(nodes);
  // Every block at first (a block picked on the canvas no longer hides the rest); "Show only the
  // selected" narrows it when asked.
  const [onlySelected, setOnlySelected] = useState(false);
  const picked = all.filter((r) => selected.includes(r.id));
  const filtered = onlySelected && picked.length ? picked : all;
  // Counted as calculated: a tree-linked block with its position's task.
  const counts = planCounts(all.map((r) => {
    const t = tree?.blocks?.[r.id];
    if (!t) return r;
    const data = mergeTreeData(r.data, t);
    return { ...r, data, task: taskOf(data) };
  }));
  const cols = planColumns({ crews });
  const u = unitAbbr(unit);
  const listId = useId();
  const [open, setOpen] = useState({});
  const standby = nodes.filter((n) => n.type === "standby").length;
  const subsystems = nodes.filter((n) => n.type === "subsystem").map((n) => n.data?.label || "Sub-system");
  const [expanding, setExpanding] = useState({ busy: false, said: null, error: null });
  const expand = async () => {
    setExpanding({ busy: true, said: null, error: null });
    try {
      const notes = await onExpand();
      setExpanding({ busy: false, said: (notes || []).join(" "), error: null });
    } catch (e) {
      setExpanding({ busy: false, said: null, error: e.message });
    }
  };

  return (
    <section className="rbd-plan" aria-label="Maintenance plan" data-wt="rbd-plan">
      <div className="rbd-plan-head">
        <h3>Maintenance plan</h3>
        <span className="text-muted sm rbd-plan-counts">
          {counts.planned} of {counts.blocks} block{counts.blocks === 1 ? "" : "s"} with planned work
          {counts.withDuty ? ` · ${counts.withDuty} running part of the time` : ""}
          {counts.problems ? ` · ${counts.problems} to finish` : ""}
        </span>
        <div className="rbd-plan-btns">
          <button type="button" className="secondary sm" onClick={onCrewsAndGroups}
                  title="Repair crews shared by planned work and repairs, and each maintenance group's set-up cost">
            Crews and groups…
          </button>
          <IconButton onClick={onClose} label="Close the maintenance plan"><CloseIcon /></IconButton>
        </div>
      </div>
      <Fold className="rbd-plan-duty" title="Runs is the share of the time a block runs. Set it when its life is in running hours.">
        <p>
          A block that runs part of the time ages only while it runs, so its life is stretched onto the calendar: a pump that runs
          25% of the time lasts four times as long in calendar time. Planned work given in running time (every
          500 running hours) is turned into calendar time through it; with Runs blank it can't be, and the
          row says so. Repairs and planned work still take calendar time. Leave it blank for a block that runs
          all the time, or whose life was measured in calendar time.
        </p>
      </Fold>
      {tree?.position && (
        <p className="rbd-plan-tree" role="note">
          Blocks standing for a position inside <strong>{tree.position.name}</strong> take their maintenance from
          that position&apos;s tasks on the Maintenance tab, read each time it&apos;s calculated. Edit a task there; here
          you set only what belongs to the diagram (duty, crew priority, a few settings under More).
        </p>
      )}
      {tree?.gone?.length > 0 && (
        <p className="rbd-plan-tree rbd-plan-gone" role="note">
          <b>{goneText(tree.gone, tree.position?.name)}</b>
        </p>
      )}
      {subsystems.length > 0 && (
        <div className="rbd-plan-subs" role="note">
          <p>
            <b>{subsystems.join(", ")}</b> {subsystems.length === 1 ? "is a sub-system" : "are sub-systems"}: a
            repairable diagram can&apos;t take {subsystems.length === 1 ? "it" : "them"} as one block, and the tasks on
            the positions inside don&apos;t reach this plan. Expand {subsystems.length === 1 ? "it" : "them"} into
            {subsystems.length === 1 ? " its" : " their"} own blocks, wired as inside (series stays series, parallel stays parallel).
          </p>
          {onExpand && (
            <button type="button" className="secondary sm" onClick={expand} disabled={expanding.busy} aria-busy={expanding.busy || undefined}>
              {expanding.busy ? "Expanding…" : "Expand sub-systems"}
            </button>
          )}
          {expanding.error && <p className="field-error" role="alert">{expanding.error}</p>}
        </div>
      )}
      {expanding.said && !subsystems.length && <p className="rbd-plan-tree" role="status">{expanding.said}</p>}
      {tree?.shutdowns?.length > 0 && <Shutdowns shutdowns={tree.shutdowns} unit={u} onTreeLink={onTreeLink} />}
      {picked.length > 0 && picked.length < all.length && (
        <p className="rbd-plan-filter">
          {onlySelected ? (
            <>
              Showing the {picked.length === 1 ? "selected block" : `${picked.length} selected blocks`}.{" "}
              <button type="button" className="link" onClick={() => { setOnlySelected(false); onShowAll?.(); }}>Show all {all.length}</button>
            </>
          ) : (
            <>
              {picked.length === 1 ? "1 block is" : `${picked.length} blocks are`} selected on the diagram.{" "}
              <button type="button" className="link" onClick={() => setOnlySelected(true)}>Show only {picked.length === 1 ? "it" : "them"}</button>
            </>
          )}
        </p>
      )}
      {onTestEvery && all.length > 0 && (
        <TestEvery shared={sharedTest(nodes, Object.keys(tree?.blocks || {}))} one={all.length === 1} unit={unit} onSet={onTestEvery} />
      )}
      {all.length === 0 ? (
        <EmptyState inline className="rbd-plan-note">Add a block to plan its maintenance.</EmptyState>
      ) : (
        <div className="maint-scroll rbd-plan-scroll">
          <table className="table table-numbers">
            <thead>
              <tr>
                <th scope="col">Block</th>
                <th scope="col">Runs <ColumnTip about="Runs">Runs X% of the time: the share of the time it runs (blank: all the time)</ColumnTip></th>
                <th scope="col" className="lbl">Task</th>
                <th scope="col">Every <ColumnTip about="Every">How often: on the calendar, or in running time through Runs</ColumnTip></th>
                <th scope="col">Takes <ColumnTip about="Takes">How long it takes the block off-line (blank: no downtime)</ColumnTip></th>
                <th scope="col">{costLabel("Cost", workspaceCurrency())} <ColumnTip about={costLabel("Cost", workspaceCurrency())}>Per task; a range like 300–700 is drawn afresh each time</ColumnTip></th>
                <th scope="col" className="lbl">Restores <ColumnTip about="Restores">What the task leaves the block as</ColumnTip></th>
                <th scope="col" className="lbl">Group <ColumnTip about="Group">Blocks in a group share a set-up cost at each stop</ColumnTip></th>
                {cols.includes("crew") && <th scope="col">Crew priority <ColumnTip about="Crew priority">Its place in the repair-crew queue: higher first</ColumnTip></th>}
                <th scope="col" className="lbl"><span className="sr-only">More</span></th>
              </tr>
            </thead>
            {filtered.map((r) => (tree?.blocks?.[r.id] ? (
              <TreeRow key={r.id} row={r} tree={tree.blocks[r.id]} unit={unit} u={u} crews={cols.includes("crew")}
                       listId={listId} open={!!open[r.id]} onToggle={() => setOpen((o) => ({ ...o, [r.id]: !o[r.id] }))}
                       onChange={(data) => onChange(r.id, data)} onTreeLink={onTreeLink} />
            ) : (
              <PlanRow key={r.id} row={r} unit={unit} u={u} crews={cols.includes("crew")} listId={listId}
                       open={!!open[r.id]} onToggle={() => setOpen((o) => ({ ...o, [r.id]: !o[r.id] }))}
                       onChange={(data) => onChange(r.id, data)} onChooseAges={onChooseAges} />
            )))}
          </table>
          <datalist id={listId}>{groupNames.map((g) => <option value={g} key={g} />)}</datalist>
        </div>
      )}
      <p className="text-muted sm rbd-plan-note">
        {restoring(tree)
          ? `Results take every task as leaving the block as good as new until the next library update; the restorations saved in the tree are used then. `
          : "Every task leaves the block as good as new. "}
        {standby ? "Standby groups take no planned work, so they aren't listed. " : ""}
        Times are in {unit ? unit.toLowerCase() : "the diagram's unit"}; the Calculator splits downtime and cost into planned and unplanned.
      </p>
    </section>
  );
}

// One block: its row, then (when open) its task's extra settings, then what's left to set.
function PlanRow({ row, unit, u, crews, listId, open, onToggle, onChange, onChooseAges }) {
  const { task } = row;
  const data = withTaskBasis(row.data);
  const s = schedule(data) || {};
  const problems = rowProblems(data, unit);
  // Running time can be chosen before a number is typed, so the row remembers the choice until then.
  const dataBasis = intervalBasis(data);
  const [basis, setBasis] = useState(dataBasis);
  useEffect(() => {
    if (dataBasis === "operating") setBasis("operating");
    else if (s.interval != null) setBasis("calendar");
  }, [dataBasis, s.interval]);
  const operating = task !== "none" && basis === "operating";
  const note = operating ? calendarNote(s.interval, data, u) : "";
  const modelled = s.duration != null && typeof s.duration === "object";
  const extras = task === "condition" || task === "test" || (task === "age" && data.maintenance_group);
  const name = row.label;
  const span = 9 + (crews ? 1 : 0);
  return (
    <tbody className={"rbd-plan-block" + (problems.length ? " has-problem" : "")}>
      <tr>
        <th scope="row" className="rbd-plan-name">
          {name}
          {row.units != null && <small className="text-muted xs">Each of its {row.units} units</small>}
        </th>
        <td className="rbd-plan-duty-cell">
          <DraftInput value={dutyText(data.duty)} parse={parseDuty} placeholder="100" label={`${name}: runs, % of the time`}
                      onCommit={(v) => onChange(setDuty(data, v))} unit="%" chars={4} />
          <small className="text-muted xs">{hasDuty(data) && data.duty < 1 ? dutyWords(data.duty, unit).replace(/^Runs \S+ of the time · /, "") : "all the time"}</small>
        </td>
        <td className="lbl">
          <Select value={task} aria-label={`${name}: task`} title={TASKS.find((t) => t.id === task)?.help}
                  onChange={(e) => onChange(setTask(data, e.target.value))}>
            {TASKS.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
          </Select>
        </td>
        <td className="rbd-plan-every">
          {task === "none" ? <span className="text-muted sm">—</span> : (
            <>
              {/* The interval and its unit as one control (InputGroup): calendar or running hours. */}
              <InputGroup label={`${name}: interval and its unit`} className="rbd-plan-every-group">
                <DraftInput value={String(s.interval ?? "")}
                            parse={(t) => parseNumber(t, { positive: true })} placeholder="—"
                            label={`${name}: every`} className="ctl rbd-plan-num"
                            onCommit={(v) => onChange(setInterval(data, v, operating ? "operating" : "calendar"))} />
                {operatingAllowed(unit) || operating ? (
                  <Select value={operating ? "operating" : "calendar"} aria-label={`${name}: counted in`}
                          title="On the calendar, or in the block's running hours (through Runs)"
                          className="ctl-unit rbd-plan-basis" onChange={(e) => { setBasis(e.target.value); onChange(setIntervalBasis(data, e.target.value)); }}>
                    <option value="calendar">{u || "calendar"}</option>
                    <option value="operating">{basisUnit("operating", u)}</option>
                  </Select>
                ) : u ? <Addon>{u}</Addon> : null}
              </InputGroup>
              {note && <small className="text-muted xs">{note}</small>}
            </>
          )}
        </td>
        <td>
          {task === "none" ? <span className="text-muted sm">—</span> : modelled ? (
            <span className="text-muted sm" title="Set as a distribution (by the assistant or an import). Type a number to replace it.">modelled
              <DraftInput value="" parse={(t) => parseNumber(t)} placeholder="replace" label={`${name}: takes`}
                          className="rbd-plan-num" onCommit={(v) => v != null && onChange(setScheduleField(data, "duration", v))} />
            </span>
          ) : (
            <DraftInput value={String(s.duration ?? "")} parse={(t) => parseNumber(t)} placeholder="none"
                        label={`${name}: takes`} unit={u} chars={5}
                        onCommit={(v) => onChange(setScheduleField(data, "duration", v || null))} />
          )}
        </td>
        <td>
          {task === "none" ? <span className="text-muted sm">—</span> : (
            <DraftInput value={costText(s.cost)} parse={parseCost} placeholder="—" label={`${name}: cost per task`}
                        className="rbd-plan-cost" inputMode="decimal"
                        onCommit={(v) => onChange(setScheduleField(data, "cost", v))} />
          )}
        </td>
        <td className="lbl">
          {task === "none" || task === "test"
            ? <span className="text-muted sm" title={task === "test" ? "A test finds hidden failures; the repair that follows restores the block" : undefined}>—</span>
            : <span title="A replacement leaves the block as good as new">{RESTORATIONS.as_new}</span>}
        </td>
        <td className="lbl">
          {task === "test" ? <span className="text-muted sm" title="A proof-tested block can't be in a maintenance group: nobody knows it has failed when the group stops">—</span> : (
            <DraftInput value={data.maintenance_group || ""} parse={(t) => ({ value: t.trim() || null, error: null })}
                        placeholder="—" label={`${name}: maintenance group`} list={listId} type="text" className="rbd-plan-group"
                        onCommit={(v) => onChange(setGroup(data, v))} />
          )}
        </td>
        {crews && (
          <td>
            <DraftInput value={String(data.crew_priority ?? "")} placeholder="0" label={`${name}: crew priority`} className="rbd-plan-num"
                        parse={(t) => (t.trim() === "" ? { value: null, error: null } : Number.isFinite(Number(t)) ? { value: Number(t), error: null } : { value: null, error: "A number" })}
                        onCommit={(v) => onChange(setCrewPriority(data, v))} />
          </td>
        )}
        <td className="lbl">
          {extras ? (
            <button type="button" className="ghost sm rbd-plan-more" aria-expanded={open} onClick={onToggle}
                    aria-label={`${name}: ${open ? "fewer" : "more"} settings`}>{open ? "Less" : "More"}</button>
          ) : null}
        </td>
      </tr>
      {open && extras && (
        <tr className="rbd-plan-extra">
          <td colSpan={span}>
            <div className="rbd-plan-pin"><ExtraFields data={data} task={task} name={name} u={operating ? basisUnit("operating", u) : u} onChange={onChange} /></div>
          </td>
        </tr>
      )}
      {problems.length > 0 && (
        <tr className="rbd-plan-problem">
          <td colSpan={span} role="status">
            <span className="rbd-plan-pin">
              {problems.join(" ")}
              {task === "age" && s.interval == null && onChooseAges && (
                <> No age in mind? <button type="button" className="link" onClick={onChooseAges}>Choose the cheapest age on the Design tab</button></>
              )}
            </span>
          </td>
        </tr>
      )}
    </tbody>
  );
}

const RESTORE_WORDS = { as_new: RESTORATIONS.as_new };

// Whether a tree-linked block's task restores it only partly while the results can't use it yet.
const restoring = (tree) => Object.values(tree?.blocks || {}).some((b) => b.restoration && b.restoration.kind !== "as_new"
  && !(b.plan && b.plan.restoration));

// A block standing for a position: its maintenance is its position's task, read from the tree and
// shown, not edited, here ("Edit in the tree"); the RBD's own settings for it (duty, crew priority,
// and under More what the task can't say) are edited as on any row.
function TreeRow({ row, tree, unit, u, crews, listId, open, onToggle, onChange, onTreeLink }) {
  const { data } = row;
  const plan = tree.plan;
  const used = tree.tasks.find((t) => t.used) || null;
  const name = row.label;
  const span = 9 + (crews ? 1 : 0);
  const problems = treeRowProblems(data, tree);
  const pos = tree.position;
  const editPath = treeTaskPath(pos.id, used ? { taskId: used.id } : { add: true });
  const follow = (e, path) => onTreeLink?.(e, path);
  const settings = data.tree_settings || {};
  const extras = plan && (plan.task === "condition" || plan.task === "test" || plan.task === "age");
  const num = (v, suffix = u) => (v == null ? <span className="text-muted sm">—</span> : <>{fmt(v)}{suffix ? ` ${suffix}` : ""}</>);
  const others = tree.tasks.filter((t) => !t.used);
  const pending = tree.pending || [];
  const pendingRestoration = tree.restoration && tree.restoration.kind !== "as_new" && pending.length > 0
    && !(tree.plan && tree.plan.restoration);
  return (
    <tbody className={"rbd-plan-block is-tree" + (problems.length ? " has-problem" : "")}>
      <tr>
        <th scope="row" className="rbd-plan-name">
          {name}
          <small className="rbd-plan-from">
            <Link to={treeTaskPath(pos.id)} onClick={(e) => follow(e, treeTaskPath(pos.id))}
                  title={`Open ${pos.name} in the tree`}>Open in the tree</Link>
          </small>
        </th>
        <td className="rbd-plan-duty-cell">
          <DraftInput value={dutyText(data.duty)} parse={parseDuty} placeholder="100" label={`${name}: runs, % of the time`}
                      onCommit={(v) => onChange(setDuty(data, v))} unit="%" chars={4} />
          <small className="text-muted xs">{hasDuty(data) && data.duty < 1 ? dutyWords(data.duty, unit).replace(/^Runs \S+ of the time · /, "") : "all the time"}</small>
          <DutyProposal proposal={tree.duty_proposal} data={data} name={name} onChange={onChange} />
        </td>
        <td className="lbl rbd-plan-tree-task">
          {plan ? (
            <>
              <span>{taskLabel(plan.task)}</span>
              <small className="text-muted xs" title={used.kind_words}>“{used.name}”</small>
            </>
          ) : (
            <>
              <span>Run to failure</span>
              <small className="text-muted xs">no maintenance tasks on {pos.name}</small>
            </>
          )}
        </td>
        <td>
          {!plan ? <span className="text-muted sm">—</span> : plan.interval == null ? <span className="text-muted sm">not set</span>
            : plan.basis === "operating" ? (
              <>
                {num(plan.interval, basisUnit("operating", u))}
                <small className="text-muted xs">{calendarNote(plan.interval, { ...data, preventive: { basis: "operating" }, inspection: undefined }, u)}</small>
              </>
            ) : num(plan.interval)}
          {plan && <small className="text-muted xs">{used.interval_words}</small>}
        </td>
        <td>{!plan ? <span className="text-muted sm">—</span> : plan.task === "condition" ? num(settings.duration) : plan.duration == null ? <span className="text-muted sm">none</span> : num(plan.duration)}</td>
        <td>
          {!plan ? <span className="text-muted sm">—</span> : plan.task === "condition" ? (
            <>
              {settings.cost == null ? <span className="text-muted sm">—</span> : costText(settings.cost)}
              <small className="text-muted xs">inspection {plan.inspection_cost == null ? "—" : fmt(plan.inspection_cost)}</small>
            </>
          ) : plan.cost == null ? <span className="text-muted sm">—</span> : fmt(plan.cost)}
        </td>
        <td className="lbl rbd-plan-restores">
          {tree.restoration ? (
            <>
              <span title={tree.restoration.note}>{tree.restoration.words || RESTORE_WORDS[tree.restoration.kind] || tree.restoration.kind}</span>
              {pendingRestoration && <small className="rbd-plan-pending" title={PENDING_WORDS}>saved · calculated as new for now</small>}
            </>
          ) : <span className="text-muted sm">—</span>}
        </td>
        <td className="lbl">
          {plan?.group ? <span title="From the task's work package">{plan.group}</span>
            : !plan || plan.task === "test" ? <span className="text-muted sm">—</span> : (
              <DraftInput value={data.maintenance_group || ""} parse={(t) => ({ value: t.trim() || null, error: null })}
                          placeholder="—" label={`${name}: maintenance group`} list={listId} type="text" className="rbd-plan-group"
                          onCommit={(v) => onChange(setGroup(data, v))} />
            )}
        </td>
        {crews && (
          <td>
            <DraftInput value={String(data.crew_priority ?? "")} placeholder="0" label={`${name}: crew priority`} className="rbd-plan-num"
                        parse={(t) => (t.trim() === "" ? { value: null, error: null } : Number.isFinite(Number(t)) ? { value: Number(t), error: null } : { value: null, error: "A number" })}
                        onCommit={(v) => onChange(setCrewPriority(data, v))} />
          </td>
        )}
        <td className="lbl">
          {extras ? (
            <button type="button" className="ghost sm rbd-plan-more" aria-expanded={open} onClick={onToggle}
                    aria-label={`${name}: ${open ? "fewer" : "more"} settings`}>{open ? "Less" : "More"}</button>
          ) : null}
        </td>
      </tr>
      {open && extras && (
        <tr className="rbd-plan-extra">
          <td colSpan={span}>
            <div className="rbd-plan-pin"><TreeFields data={data} task={plan.task} name={name} u={plan.basis === "operating" ? basisUnit("operating", u) : u} settings={settings} onChange={onChange} /></div>
          </td>
        </tr>
      )}
      <tr className="rbd-plan-treenote">
        <td colSpan={span}>
          <span className="rbd-plan-pin">
            <Link to={editPath} onClick={(e) => follow(e, editPath)} className="rbd-plan-edit-tree">
              {used ? "Edit in the tree" : "Add a task in the tree"}
            </Link>
            {used?.crew ? <span className="text-muted sm"> · {used.crew}</span> : null}
            {others.length > 0 && <span className="text-muted sm"> · also on {pos.name}, not modelled: {others.map((t) => t.name).join(", ")}</span>}
            {[...tree.flags, ...tree.notes.filter((n) => !/a block takes one today/.test(n)), ...(tree.repair_missing ? [tree.repair_missing] : [])]
              .map((t) => <span key={t} className="text-muted sm"> {t}</span>)}
            {pending.map((t) => <span key={t} className="rbd-plan-pending"> {t}</span>)}
          </span>
        </td>
      </tr>
      {problems.length > 0 && (
        <tr className="rbd-plan-problem">
          <td colSpan={span} role="status"><span className="rbd-plan-pin">{problems.join(" ")}</span></td>
        </tr>
      )}
    </tbody>
  );
}

// The Runs % the position's running-hours meter suggests ("Runs 25% of the time"): a proposal beside
// the block's own (data.duty), applied only when the user says so.
function DutyProposal({ proposal, data, name, onChange }) {
  if (!proposal) return null;
  const same = hasDuty(data) ? Math.abs(Number(data.duty) - proposal.duty) < 0.0005 : proposal.duty >= 0.9995;
  return (
    <small className="rbd-plan-proposal text-muted xs" title={`${proposal.words}, ${proposal.basis}`}>
      Meter: {proposal.percent}%
      {!same && (
        <button type="button" className="link" onClick={() => onChange(setDuty(data, proposal.duty))}
                aria-label={`${name}: set Runs from the meter, ${proposal.words.toLowerCase()}`}>Use</button>
      )}
    </small>
  );
}

// The shutdowns on the diagram's position or inside it (work packages that are shutdowns, read from
// the tree like the tasks): when, how long, what they take down, and the blocks done at each.
function Shutdowns({ shutdowns, unit, onTreeLink }) {
  return (
    <div className="rbd-plan-shuts" role="group" aria-label="Shutdowns">
      <h4>Shutdowns</h4>
      <ul>
        {shutdowns.map((s) => {
          const path = packagePath(s.package.id);
          return (
            <li key={s.package.id}>
              <Link to={path} onClick={(e) => onTreeLink?.(e, path)}><strong>{s.name}</strong></Link>
              {" "}<span className="text-muted sm">on {s.position.name} · {s.when}{s.next ? ` · next ${s.next}` : ""} · {s.words}</span>
              <span className="text-muted sm">
                {" · takes down "}{s.scope ? (s.scope.length ? s.scope.map((b) => b.label).join(", ") : "no block here") : "the whole system"}
                {s.spec ? ` (${fmt(s.spec.duration)} ${unit} each time)` : ""}
              </span>
              {s.blocks.length > 0 && (
                <span className="text-muted sm"> · done at it: {s.blocks.map((b) => b.label + (b.older_than ? ` (if older than ${b.older_than.value} ${b.older_than.unit})` : "")).join(", ")}</span>
              )}
              {s.flags.map((f) => <span key={f} className="text-muted sm"> {f}</span>)}
              {s.pending && <span className="rbd-plan-pending"> {s.pending} Until then the results have no shutdowns.</span>}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

// Chances and shares, typed as percentages and kept as fractions.
const PERCENT_KEYS = new Set(["threshold", "coverage"]);

// The RBD's own settings for a tree-linked block: what its task can't say.
function TreeFields({ data, task, name, u, settings, onChange }) {
  const field = (key, label, hint, parse) => (
    <PlanField key={key} label={label} hint={hint}>
      {(onError) => (
        <DraftInput value={key === "cost" ? costText(settings[key]) : PERCENT_KEYS.has(key) ? percentText(settings[key]) : String(settings[key] ?? "")} parse={parse}
                    placeholder="—" label={`${name}: ${label.toLowerCase()}`} className="rbd-plan-num"
                    keepInvalid={PERCENT_KEYS.has(key)} onError={onError}
                    onCommit={(v) => onChange(setTreeSetting(data, key, v))} />
      )}
    </PlanField>
  );
  return (
    <div className="rbd-plan-fields">
      {task === "condition" && field("threshold", "Replace above (%)", "chance of failing before the next inspection, e.g. 5", parsePercent)}
      {task === "condition" && field("cost", "Replacement cost", "the inspection task's cost is the inspection's", parseCost)}
      {task === "condition" && field("duration", "Replacement takes", `${u} off-line`, (t) => parseNumber(t))}
      {task === "age" && field("opportunity", "Renew early from age", `${u} · at a stop of its group`, (t) => parseNumber(t))}
      {task === "test" && field("offset", "First test at", `${u} · stagger redundant channels`, (t) => parseNumber(t))}
      {task === "test" && field("coverage", "Coverage (%)", "share of failures a test finds · blank = all", parsePercent)}
      {task === "test" && Number(settings.coverage) < 1 && settings.coverage != null &&
        field("full_test", "Full test every", `${u} · a multiple of the test interval`, (t) => parseNumber(t, { positive: true }))}
    </div>
  );
}

// A task's own settings: the threshold and inspection cost of a replacement on condition, early
// renewal at a group stop, a proof test's first test, coverage and full test.
function ExtraFields({ data, task, name, u, onChange }) {
  const s = schedule(data) || {};
  const field = (key, label, hint, parse, extra = {}) => (
    <PlanField key={key} label={label} hint={hint}>
      {(onError) => (
        <DraftInput value={key === "inspection_cost" ? costText(s[key]) : PERCENT_KEYS.has(key) ? percentText(s[key]) : String(s[key] ?? "")} parse={parse}
                    placeholder="—" label={`${name}: ${label.toLowerCase()}`} className="rbd-plan-num" {...extra}
                    keepInvalid={PERCENT_KEYS.has(key)} onError={onError}
                    onCommit={(v) => onChange(setScheduleField(data, key, v))} />
      )}
    </PlanField>
  );
  return (
    <div className="rbd-plan-fields">
      {task === "condition" && field("threshold", "Replace above (%)", "chance of failing before the next inspection, e.g. 5",
        parsePercent)}
      {task === "condition" && field("inspection_cost", "Cost per inspection", "optional", parseCost)}
      {task === "age" && field("opportunity", "Renew early from age", `${u} · at a stop of its group`, (t) => parseNumber(t))}
      {task === "test" && field("offset", "First test at", `${u} · stagger redundant channels`, (t) => parseNumber(t))}
      {task === "test" && field("coverage", "Coverage (%)", "share of failures a test finds · blank = all", parsePercent)}
      {task === "test" && Number(s.coverage) < 1 && s.coverage != null &&
        field("full_test", "Full test every", `${u} · a multiple of the test interval`, (t) => parseNumber(t, { positive: true }))}
    </div>
  );
}

// A task setting: its label, the input, then one line under it: why the value isn't allowed (an
// InlineError, never only a hover title) or else the hint.
function PlanField({ label, hint, children }) {
  const [error, setError] = useState(null);
  return (
    <label className="rbd-plan-field">
      <span>{label}</span>
      {children(setError)}
      {error ? <InlineError as="small" className="xs">{error}</InlineError>
        : hint && <small className="text-muted xs">{hint}</small>}
    </label>
  );
}

// An input that keeps what's being typed and commits only what parses ("300–" isn't a cost yet).
// It follows the value from outside unless it has the focus. With `keepInvalid`, a number out of its
// range (a coverage of 120%) is committed as typed (the parse's `invalid`), so the diagram's check
// refuses it and stops the calculation, and the reason stays shown (`onError`) while it's there.
// A safety function's elements are mostly tested at one shutdown: their interval, typed once.
function TestEvery({ shared, one, unit, onSet }) {
  const [text, setText] = useState(shared == null ? "" : String(shared));
  useEffect(() => { if (shared != null) setText(String(shared)); }, [shared]);
  const typed = parseNumber(text, { positive: true });
  const ready = !typed.error && typed.value != null;
  return (
    <form className="cluster items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (ready) onSet(typed.value); }}>
      <Field label={one ? "Proof-test the block every" : "Proof-test every block, every"} size="compact" error={text.trim() ? typed.error : null}>
        <QuantityInput type="text" size="compact" value={text} unit={unitAbbr(unit)} chars={8} inputMode="decimal"
                       onChange={setText} />
      </Field>
      <Button type="submit" size="sm" variant="secondary" disabled={!ready || typed.value === shared}
              reason={typed.value === shared && ready ? (one ? "The block is tested at this interval" : "Every block is tested at this interval") : null}>
        {one ? "Set" : "Set for every block"}
      </Button>
    </form>
  );
}

function DraftInput({ value, parse, onCommit, label, placeholder, className = "", type = "text", list, inputMode, unit, chars,
                      keepInvalid = false, onError }) {
  const [text, setText] = useState(value);
  const [error, setError] = useState(() => (keepInvalid ? parse(value).error || null : null));
  const focused = useRef(false);
  useEffect(() => {
    if (!focused.current) {
      setText(value);
      setError(keepInvalid ? parse(value).error || null : null);
    }
  }, [value]);
  useEffect(() => { onError?.(error); }, [error]);
  const onFocus = () => { focused.current = true; };
  const onBlur = () => { focused.current = false; if (!error) setText(value); };
  const change = (t) => {
    setText(t);
    const p = parse(t);
    setError(p.error);
    if (!p.error) onCommit(p.value);
    else if (keepInvalid && p.invalid !== undefined) onCommit(p.invalid);
  };
  // With a unit ("%", "h"): the number and its unit as one control (QuantityInput); "" shows no unit.
  if (unit !== undefined) {
    return (
      <QuantityInput type="text" size="compact" value={text} placeholder={placeholder} label={label} unit={unit} chars={chars}
                     inputMode={inputMode || "decimal"} invalid={!!error || undefined} title={error || undefined}
                     onFocus={onFocus} onBlur={onBlur} onChange={change} />
    );
  }
  return (
    <TextInput size="compact" type={type} value={text} placeholder={placeholder} aria-label={label} list={list}
               inputMode={inputMode || (type === "text" && !list ? "decimal" : undefined)}
               className={className || undefined} aria-invalid={error ? "true" : undefined}
               title={error || undefined}
               onFocus={onFocus} onBlur={onBlur}
               onChange={(e) => change(e.target.value)} />
  );
}
