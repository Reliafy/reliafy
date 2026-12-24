import { useCallback, useEffect, useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import FormModal from "../components/ui/FormModal.jsx";
import { RollupBadges } from "../components/RcmStatusBadge.jsx";
import { listFailureReports, listRcmStudies, createRcmStudy, deleteRcmStudy, getWorkspaceRcm } from "../api.js";
import { rcmDecidedText, rcmTreeRoots } from "../rcmTreeRoots.js";
import { explorerPath } from "../assetTree.js";
import { relativeTime } from "../instrument.js";
import { SectionHeader, SectionList, SectionToolbar, countText } from "../components/SectionPage.jsx";
import { PlusIcon, RowActions, RowLink, itemName, rowOpen } from "../components/LibRows.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm } from "../confirm.js";
import "../components/RegisterList.css";
import { formatCount } from "../format.js";
import Callout from "../components/ui/Callout.jsx";
import { TextArea, TextInput } from "../components/ui/Controls.jsx";
import Field from "../components/ui/Field.jsx";
import { CapDialog, LastPlaceNote, NewCapNotice, StorageCapNotice, usePlaces } from "../components/StorageCap.jsx";

import Section from "../components/ui/Section.jsx";
// The RCM section's landing page, its studies: rollup badge strip per study, create modal, free-plan cap
// nudge on 402.
export default function RcmHome() {
  const navigate = useNavigate();
  const [studies, setStudies] = useState(null);
  const [error, setError] = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [system, setSystem] = useState("");
  const [description, setDescription] = useState("");

  // The RCM done on the asset tree (where a study's decisions drive the tasks): one row per
  // asset, opening its RCM tab. Not offered where the asset tree isn't (the read is refused), nor
  // where the tree has its FME(C)A alone (that account has no RCM tab).
  const [onTree, setOnTree] = useState(null);
  useEffect(() => {
    let on = true;
    getWorkspaceRcm().then((d) => { if (on && !d.fmea_only) setOnTree(rcmTreeRoots(d)); }, () => {});
    return () => { on = false; };
  }, []);

  const [loadError, setLoadError] = useState(null);
  const refresh = useCallback(() => {
    setLoadError(null);
    listRcmStudies()
      .then((d) => setStudies(d.studies || []))
      .catch(setLoadError);
  }, []);
  useEffect(() => refresh(), [refresh]);
  // Somebody looking for a failure that was reported comes to Maintenance first: with no studies here, the page
  // says where the reports are. Not said when there are none, or where the asset tree isn't.
  const none = studies?.length === 0;
  const [reports, setReports] = useState(0);
  useEffect(() => {
    if (!none) return undefined;
    let on = true;
    listFailureReports({ limit: 1 }).then((d) => { if (on) setReports(d?.total || 0); }, () => {});
    return () => { on = false; };
  }, [none]);
  const { hit: full, last } = usePlaces("rcm_studies", studies); // the Free plan's place for one

  // FormModal sends it once, says "Creating…" and shows a refusal, the free plan's limit too.
  const onCreate = async () => {
    const study = await createRcmStudy(name.trim(), system.trim(), description.trim());
    navigate(`/maintenance/rcm/${study.id}`);
  };

  const confirm = useConfirm();
  const onDelete = async (s) => {
    if (!(await confirm(deleteOrRemoveConfirm(s, "study", { name: itemName(s) })))) return;
    try {
      await deleteRcmStudy(s.id);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const open = (id) => navigate(`/maintenance/rcm/${id}`);
  const newStudy = <button onClick={() => setModalOpen(true)}><PlusIcon /> New study</button>;

  return (
    <div className="app">
      <SectionHeader
        section="maintenance"
        title="RCM studies"
        purpose="Your RCM studies: every maintenance decision links to the analysis behind it, re-checked each time you open the study."
        help={{ guide: "rcm-study" }}
        primary={newStudy}
      />

      {error && <Callout tone="danger">{error}</Callout>}
      <StorageCapNotice kind="rcm_studies" one="RCM study" many="RCM studies" rows={studies} />

      <SectionList
        loadError={loadError}
        onRetry={refresh}
        rows={studies}
        noun={["study", "studies"]}
        fields={(s) => [s.name, s.system]}
        empty={{
          title: "No RCM studies yet",
          body: (
            <>
              Create one and build its worksheet: each function, how it fails, what causes the failure, and the decision for each cause.
              {reports > 0 && <><br />{reports === 1 ? "1 failure report is" : `${formatCount(reports)} failure reports are`} on your assets, under History: <Link to={explorerPath("positions", { tab: "reports" })}>open Assets</Link>.</>}
            </>
          ),
          action: newStudy,
        }}
        head={[
          <th key="s" style={{ width: "34%" }}>Study</th>,
          <th key="y" className="lib-opt">System</th>,
          <th key="e">Evidence</th>,
          <th key="u" className="lib-opt">Updated</th>,
          <th key="a"><span className="sr-only">Actions</span></th>,
        ]}
        render={(s) => (
          <tr key={s.id} className="is-clickable" onClick={() => open(s.id)}>
            <td>
              <div className="lib-name">
                {itemName(s)}
              </div>
            </td>
            <td className="text-muted sm lib-opt">{s.system || "—"}</td>
            <td>
              {s.rollup?.decided ? (
                <RollupBadges rollup={s.rollup} />
              ) : (
                <span className="text-muted sm">{s.rollup?.modes ? `${s.rollup.modes} modes` : "Empty"}</span>
              )}
            </td>
            <td className="text-muted sm lib-opt">{relativeTime(s.updated_at || s.created_at)}</td>
            <RowActions item={s} onOpen={() => open(s.id)} onDelete={() => onDelete(s)} />
          </tr>
        )}
      />

      {onTree?.length > 0 && (
        <Section className="ruled section-more" headingLevel={2} title="On your asset tree">
          <p className="text-muted m-0">
            RCM done on the asset tree sets the positions&apos; maintenance tasks directly. Open an asset to carry on there.
          </p>
          <SectionToolbar count={countText(onTree.length, onTree.length, ["position", "positions"])} />
          <div className="lib list-rows maint-scroll rcm-on-tree-list">
            <table className="table">
              <thead>
                <tr>
                  <th>Position</th>
                  <th className="num">Positions with RCM</th>
                  <th className="num">Failure modes decided</th>
                  <th><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {onTree.map((r) => {
                  const to = explorerPath("positions", { sel: r.id, tab: "rcm" });
                  const name = r.name || "Unnamed position";
                  return (
                    <tr key={r.id} className="is-clickable" onClick={rowOpen(navigate, to)}>
                      <td>
                        <RowLink to={to}>{name}</RowLink>
                        {r.path && <div className="text-muted sm reg-sub" title={r.path}>{r.path}</div>}
                      </td>
                      <td className="num" data-label="Positions with RCM">{formatCount(r.positions)}</td>
                      <td className={"num" + (r.modes ? "" : " text-muted sm")} data-label="Failure modes decided">{rcmDecidedText(r)}</td>
                      <RowActions name={name} to={to}
                                  actions={[{ id: "tasks", label: "Open its maintenance tasks", onSelect: () => navigate(explorerPath("positions", { sel: r.id, tab: "maintenance" })) }]} />
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Section>
      )}

      {modalOpen && full && (
        <CapDialog title="New RCM study" onClose={() => setModalOpen(false)}><NewCapNotice kind="rcm_studies" hit={full} /></CapDialog>
      )}
      {modalOpen && !full && (
        <FormModal
          title="New RCM study"
          onClose={() => setModalOpen(false)}
          submitLabel="Create study"
          pendingLabel="Creating…"
          canSubmit={!!name.trim()}
          missing={name.trim() ? "" : "Name the study to create it."}
          submitOnEnter
          onSubmit={onCreate}
        >
          <NewCapNotice kind="rcm_studies" hit={null} />
          <LastPlaceNote last={last} />
          {onTree !== null && (
            <p className="text-muted m-0">
              A study here stands on its own. To tie the RCM to your equipment (its tasks then go on the positions), start it on the
              asset tree instead: <Link to={explorerPath("positions", { tab: "rcm" })}>open the asset tree&apos;s RCM</Link>.
            </p>
          )}
          <Field label="Name">
            <TextInput
              autoFocus
              value={name}
              placeholder="e.g. Conveyor line 2 — RCM"
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field label="System" optional>
            <TextInput
              value={system}
              placeholder="e.g. Conveyor line 2"
              onChange={(e) => setSystem(e.target.value)}
            />
          </Field>
          <Field label="Description" optional>
            <TextArea
              rows={2}
              value={description}
              placeholder="Scope, operating context, assumptions"
              onChange={(e) => setDescription(e.target.value)}
            />
          </Field>
        </FormModal>
      )}
    </div>
  );
}
