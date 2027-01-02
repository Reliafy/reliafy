import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { approvalsApi } from "../../api.js";
import { groupLabel, placeOptions, standInText } from "../../approvals.js";
import { sentence } from "../../plotTheme.js";
import { useRoles } from "../../RolesProvider.jsx";
import usePhone from "../../usePhone.js";
import { useConfirm } from "../ConfirmProvider.jsx";
import LoadFailed from "../LoadFailed.jsx";
import { RowMore } from "../LibRows.jsx";
import TablePane from "../TablePane.jsx";
import Button from "../ui/Button.jsx";
import Callout, { InlineError } from "../ui/Callout.jsx";
import Card, { CardHeader } from "../ui/Card.jsx";
import Chip from "../ui/Chip.jsx";
import EmptyState from "../ui/EmptyState.jsx";
import Fold from "../ui/Fold.jsx";
import Loading from "../ui/Loading.jsx";
import Section from "../ui/Section.jsx";
import ApprovalHistory from "./ApprovalHistory.jsx";
import { GroupModal, MembersModal, StandInModal } from "./ApprovalModals.jsx";
import ApprovalRuleForm from "./ApprovalRuleForm.jsx";
import ApprovalTry from "./ApprovalTry.jsx";
import "./Approvals.css";

const LEAD = "Changes wait only where a rule below says so.";

// Team settings › Approvals (Organisation › Approvals on a self-hosted copy): the
// team's rules, groups and stand-ins. The owner and administrators change them;
// everyone in the team reads them. `workspace`: the team, when it isn't the one
// being worked in. Shown only with Reliafy Maintenance, whose changes they're about.
export default function ApprovalSettings(props) {
  const { has } = useRoles();
  return has.maintenance ? <Approvals {...props} /> : null;
}

function Approvals({ workspace = null }) {
  const [api] = useState(() => approvalsApi(workspace));
  const { noteUse, has } = useRoles();
  const confirm = useConfirm();
  const phone = usePhone();
  const [data, setData] = useState(null);
  const [loadError, setLoadError] = useState(null);
  const [error, setError] = useState(null);
  // null: the settings; { kind: "rule", rule? } or { kind: "try" }: the pane in their place.
  const [pane, setPane] = useState(null);
  const [modal, setModal] = useState(null); // { kind: "group", group? } | { kind: "standin" }
  const [tree, setTree] = useState(null);
  const heading = useRef(null);
  const back = useRef(null); // the button that opened the pane

  const load = useCallback(() => {
    setLoadError(null);
    api.settings().then(setData).catch(setLoadError);
  }, [api]);
  useEffect(() => load(), [load]);
  // The assets and places, read once something needs them.
  useEffect(() => {
    if (pane && !tree) api.places().then(setTree).catch(() => setTree({}));
  }, [api, pane, tree]);
  useEffect(() => {
    if (pane) heading.current?.focus();
    else back.current?.focus?.();
  }, [pane]);

  // Linked to from Maintenance › Approvals ("Rules and groups"): the page is read first, then this.
  const { hash } = useLocation();
  const ready = !!data;
  useEffect(() => {
    if (ready && hash === "#approvals") document.getElementById("approvals")?.scrollIntoView({ block: "start" });
  }, [ready, hash]);

  if (loadError) return <LoadFailed what="Couldn't load the approvals." error={loadError} onRetry={load} />;
  if (!data) return <Loading card />;
  if (!data.team) return <Card as="section" id="approvals"><CardHeader title="Approvals" subtitle={data.why} /></Card>;

  const places = tree && placeOptions(tree);
  const open = (next) => { back.current = document.activeElement; setError(null); setPane(next); };
  const saved = (d) => { setData(d); setPane(null); setModal(null); if (d.rules.length) noteUse("approvals"); };
  const act = async (what) => {
    setError(null);
    try { saved(await what()); } catch (e) { setError(e.message); }
  };

  if (pane) {
    const title = pane.kind === "try" ? "Try a change" : pane.rule ? "Change a rule" : "Add a rule";
    return (
      <TablePane title={title} subject="Approvals" phone={phone} headingRef={heading} onClose={() => setPane(null)} className="appr-pane">
        {pane.kind === "try"
          ? <div className="appr-form"><p className="m-0 text-muted">Make up a change and see who would be asked. Nothing is saved or sent.</p>
            <ApprovalTry api={api} settings={data} places={places} /></div>
          : <ApprovalRuleForm api={api} settings={data} places={places} rule={pane.rule} onSaved={saved} onCancel={() => setPane(null)} />}
      </TablePane>
    );
  }

  const can = data.can_change;
  const removeRule = async (r) => {
    if (await confirm({ title: "Remove this rule?", body: `“${r.title}” stops applying to new changes. Requests already sent still wait for their answers.`,
      confirmLabel: "Remove the rule" })) act(() => api.removeRule(r));
  };
  const removeGroup = async (g) => {
    setModal(null);
    if (await confirm({ title: `Remove ${g.name}?`, body: `No rule uses this group. The people in it stay in the team.${has.work_orders ? " Work orders given to it stay in its name until you give them to somebody else." : ""}`, confirmLabel: "Remove the group" })) {
      act(() => api.removeGroup(g.id));
    }
  };

  const removeStandIn = async (x) => {
    if (await confirm({ title: "Remove this stand-in?", body: `${x.stand_in.name} stops answering for ${x.person.name}. Answers already given stay.`,
      confirmLabel: "Remove the stand-in" })) act(() => api.removeStandIn(x.id));
  };

  return (
    <Card as="section" id="approvals" aria-label="Approvals">
      <CardHeader title="Approvals" subtitle={LEAD} actions={(
        <>
          {data.rules.length > 0 && <Button variant="secondary" onClick={() => open({ kind: "try" })}>Try a change</Button>}
          {can && <Button variant="secondary" onClick={() => open({ kind: "rule" })}>Add a rule</Button>}
        </>
      )} />
      {error && <Callout tone="danger">{error}</Callout>}
      <div className="stack gap-4">
        {data.rules.length === 0 ? (
          <EmptyState card={false} title="No rules yet, so nothing waits"
                      body={can ? "A rule says which changes wait, and who has to say yes. Make a group first if a team approves together."
                        : "The team's owner or an administrator can add one."} />
        ) : (
          <ul className="appr-rules">
            {data.rules.map((r) => (
              <li key={r.id} className="appr-rule">
                <div className="appr-rule-text">
                  {can ? <Button variant="link" className="quiet lib-name" onClick={() => open({ kind: "rule", rule: r })}>{r.title}</Button>
                    : <span className="lib-name">{r.title}</span>}
                  {r.covers && <span className="text-muted sm">{r.covers}</span>}
                  <span className="appr-who">{r.who.join("  →  ")}</span>
                  <span className="text-muted sm">{sentence(r.options.join(" · "))}</span>
                  {r.problems.map((p) => <InlineError key={p}>{p}</InlineError>)}
                </div>
                {can && <RowMore name={r.title} actions={[{ id: "edit", label: "Edit…", onSelect: () => open({ kind: "rule", rule: r }) }]}
                                 onDelete={() => removeRule(r)} deleteLabel="Remove…" />}
              </li>
            ))}
          </ul>
        )}

        <Section title="Groups" className="ruled" action={can ? { label: "Add a group", plus: true, onClick: () => setModal({ kind: "group" }) } : null}>
          {data.groups.length === 0 ? <EmptyState inline>No groups yet. A rule can also ask people by name.</EmptyState> : (
            <div className="cluster gap-2">
              {data.groups.map((g) => (
                <Chip key={g.id} tone={g.empty ? "warning" : "neutral"} onClick={() => setModal({ kind: "group", group: g })}>
                  {groupLabel(g)}{g.empty ? ", nobody can answer" : ""}</Chip>
              ))}
            </div>
          )}
        </Section>

        <Section title="While someone is away" className="ruled"
                 action={{ label: "Name a stand-in", plus: true, onClick: () => setModal({ kind: "standin" }) }}>
          {data.stand_ins.length === 0 ? <EmptyState inline>Nobody has a stand-in. Someone can answer for you between two dates.</EmptyState> : (
            <ul className="appr-rules">
              {data.stand_ins.map((x) => (
                <li key={x.id} className="appr-rule">
                  <div className="appr-rule-text"><span>{standInText(x)}{x.now && <> <Chip tone="accent">Now</Chip></>}</span></div>
                  {x.mine && <RowMore name={standInText(x)} deleteLabel="Remove…" onDelete={() => removeStandIn(x)} />}
                </li>
              ))}
            </ul>
          )}
        </Section>

        <Fold title="Who changed the rules"><ApprovalHistory api={api} at={data} /></Fold>
      </div>

      {modal?.kind === "group" && !can && <MembersModal group={modal.group} onClose={() => setModal(null)} />}
      {modal?.kind === "group" && can && <GroupModal api={api} settings={data} group={modal.group} onSaved={saved} onClose={() => setModal(null)}
                                              onRemove={modal.group && !modal.group.used_by.length ? () => removeGroup(modal.group) : null} />}
      {modal?.kind === "standin" && <StandInModal api={api} settings={data} onSaved={saved} onClose={() => setModal(null)} />}
    </Card>
  );
}
