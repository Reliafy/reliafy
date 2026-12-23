import { useCallback, useEffect, useState } from "react";
import { useNavigate, useLocation, Link } from "react-router-dom";
import FormModal from "../components/ui/FormModal.jsx";
import ChoiceChips from "../components/ui/ChoiceChips.jsx";
import Select from "../components/Select.jsx";
import { listFleets, createFleet, deleteFleet, getFleet, listModels, listAltModels, listRecurrentModels } from "../api.js";
import Card, { CardHeader } from "../components/ui/Card.jsx";
import ScrollCue from "../components/ui/ScrollCue.jsx";
import { MAX_COMPARE, compareRows } from "../fleetCompare.js";
import { workspaceCurrency } from "../money.js";
import { relativeTime } from "../instrument.js";
import Chip from "../components/ui/Chip.jsx";
import { SectionHeader, SectionList } from "../components/SectionPage.jsx";
import { PlusIcon, RowActions, RowLink, itemName, rowOpen } from "../components/LibRows.jsx";
import { formatExpected } from "../format.js";
import { notListedText } from "../fleetAssumptions.js";
import { modelFromSearch, plainName } from "../modelNext.js";
import ClassForecastList from "../components/ClassForecastList.jsx";
import { useRoles } from "../RolesProvider.jsx";
import { useConfirm } from "../components/ConfirmProvider.jsx";
import { deleteOrRemoveConfirm } from "../confirm.js";
import LoadFailed from "../components/LoadFailed.jsx";
import Loading from "../components/ui/Loading.jsx";
import { Checkbox, TextInput } from "../components/ui/Controls.jsx";
import Field from "../components/ui/Field.jsx";
import Callout from "../components/ui/Callout.jsx";
import { CapDialog, LastPlaceNote, NewCapNotice, StorageCapNotice, usePlaces } from "../components/StorageCap.jsx";

// A forecast's row figure: "≈ 40.3 in 12 months" as last worked out (the list works nothing out:
// opening a forecast does), or why there isn't one.
function expectedCell(f) {
  if (!f.n_items) return <span className="text-muted sm">No items yet</span>;
  if (f.forecast_status === "pending") return <span className="text-muted sm">Open it to work it out</span>;
  if (f.forecast_status !== "ok") return <span className="text-muted sm">{f.headline}</span>;
  // Items with no usage don't age: the forecast's 0 isn't an answer.
  if (!f.expected && !(Number(f.settings?.default_rate) > 0)) {
    return <span className="text-muted sm">Usage not set</span>;
  }
  const periods = f.settings?.periods ?? 12;
  const label = String(f.settings?.period_label || "months");
  const word = Number(periods) === 1 ? label.replace(/s$/i, "") : label;
  const figure = `${formatExpected(f.expected, { approx: true })} in ${periods} ${word}`;
  if (!f.figure_at) return figure;
  return (
    <>
      {figure}
      <div className="text-muted sm">worked out {relativeTime(f.figure_at)}</div>
    </>
  );
}

// To typing in a life (NewModelPage's parameters), which comes back to the new forecast with it chosen.
const paramsPath = (name, more = {}) =>
  `/models/new?${new URLSearchParams({ mode: "params", then: "forecast", ...(name.trim() ? { fleet: name.trim() } : {}), ...more })}`;

const HELP = { walkthrough: "fleet", guide: "forecast-fleet-failures-and-spares" };

// 2–4 ticked forecasts side by side (a pane above the list, not a dialog):
// failures, the spares answer and cost, each as its forecast page shows it.
function FleetCompare({ ids, onClear }) {
  const [loaded, setLoaded] = useState({});
  const [error, setError] = useState(null);
  useEffect(() => {
    let live = true;
    ids.filter((id) => !loaded[id]).forEach((id) => {
      getFleet(id).then((f) => live && setLoaded((m) => ({ ...m, [id]: f })))
        .catch((e) => live && setError(e.message));
    });
    return () => { live = false; };
    // loaded is read to skip ones already fetched
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids.join(",")]);
  const fleets = ids.map((id) => loaded[id]).filter(Boolean);
  const { columns, rows } = compareRows(fleets, workspaceCurrency());
  return (
    <Card className="fleet-compare" data-testid="fleet-compare">
      <CardHeader
        title={`Comparing ${ids.length} forecasts`}
        subtitle="Each as saved, from its own model, items and settings. Ranges are 90%."
        actions={<button className="secondary sm" onClick={onClear}>Close</button>}
      />
      {error && <LoadFailed what="Couldn't load the fleets." error={error} />}
      {fleets.length < ids.length ? (!error && <Loading />) : (
        <ScrollCue className="table-scroll">
          <table className="table table-compact">
            <thead>
              <tr>
                <th><span className="sr-only">Figure</span></th>
                {columns.map((c, j) => <th key={ids[j]} className="num"><Link to={`/forecasts/${ids[j]}`}>{c}</Link></th>)}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.label}>
                  <th scope="row">{r.label}</th>
                  {r.values.map((v, j) => <td key={ids[j]} className="num">{v}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </ScrollCue>
      )}
    </Card>
  );
}

// Decisions › Forecasts: the failure forecasts, one row per fleet with its live
// expected-failure headline, then (with Reliafy Maintenance) the position
// classes' forecasts from their own pooled history.
export default function FleetForecasts() {
  const navigate = useNavigate();
  const { has } = useRoles();
  const [fleets, setFleets] = useState(null);
  const [error, setError] = useState(null);
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [modelId, setModelId] = useState("");
  const [models, setModels] = useState([]);
  // "life": first failures / with replacement; "recurrent": repairable items,
  // every failure counted (#235).
  const [modelKind, setModelKind] = useState("life");
  const [recurrentModels, setRecurrentModels] = useState([]);
  const [hiddenCovariate, setHiddenCovariate] = useState(0);
  const [notListed, setNotListed] = useState(""); // the saved models a forecast can't use, and why
  // Forecasts ticked to compare (ids, in the order ticked), and whether the pane is open.
  const [ticked, setTicked] = useState([]);
  const [comparing, setComparing] = useState(false);
  const tick = (id) => {
    setTicked((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id].slice(-MAX_COMPARE)));
  };

  const [loadError, setLoadError] = useState(null);
  const refresh = useCallback(() => {
    setLoadError(null);
    listFleets()
      .then((d) => setFleets(d.fleets || []))
      .catch(setLoadError);
  }, []);
  useEffect(() => refresh(), [refresh]);
  const { hit: full, last } = usePlaces("fleets", fleets); // the Free plan's place for one

  // ``preset`` (a model's "Forecast a fleet", #294): that model chosen and
  // the forecast named after it.
  const openCreate = async (preset = null) => {
    setModalOpen(true);
    if (preset) {
      setModelKind("life");
      setModelId("");
    }
    // Replaceable equipment: life distributions, regression models and ALT
    // models (#234) — a regression or ALT fleet forecasts each item at its own
    // covariates or stress; picker values carry the kind, "alt:<id>" for an
    // ALT model. Repairable equipment: recurrent-event models (#235).
    const [life, alt, rec] = await Promise.all([
      listModels().then((d) => d.models || []).catch(() => []),
      listAltModels().then((d) => d.models || []).catch(() => []),
      listRecurrentModels().then((d) => d.models || []).catch(() => []),
    ]);
    const plain = life.filter((m) => m.kind === "distribution" && m.distribution);
    const regression = life.filter((m) => m.kind === "regression");
    const asOpt = (m, value, hint) => ({ value, label: m.name, hint, savedAt: m.created_at });
    setModels([
      ...(plain.length ? [{ heading: "Life distributions" }] : []),
      ...plain.map((m) => asOpt(m, m.id, m.distribution)),
      ...(regression.length ? [{ heading: "Regression models — each item at its own covariates" }] : []),
      ...regression.map((m) => asOpt(m, m.id, m.distribution)),
      ...(alt.length ? [{ heading: "ALT models — each item at its own stress" }] : []),
      ...alt.map((m) => asOpt(m, `alt:${m.id}`, [m.distribution, m.life_model].filter(Boolean).join(" · "))),
    ]);
    setNotListed(notListedText(life));
    // Covariate (proportional intensity) models can't drive a forecast yet: the
    // items carry no covariate values. They're left out, and the dialog says why.
    setRecurrentModels(rec.filter((m) => m.family !== "regression").map((m) => asOpt(m, m.id, m.model)));
    setHiddenCovariate(rec.filter((m) => m.family === "regression").length);
    const chosen = preset && [...plain, ...regression].find((m) => m.id === preset);
    if (chosen) {
      setModelId(chosen.id);
      setName((n) => n || `${plainName(chosen.name)} fleet`);
    }
  };

  // Opened as /forecasts?new=1: the new-forecast dialog, with &model=<id> chosen
  // and &name= filled in when the link carries them. The query is dropped so a reload doesn't reopen it.
  const { search } = useLocation();
  useEffect(() => {
    const query = new URLSearchParams(search);
    if (query.get("new") !== "1") return;
    const named = query.get("name");
    navigate("/forecasts", { replace: true });
    if (named) setName(named);
    openCreate(modelFromSearch(search));
    // openCreate is this render's; it runs once per link.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search]);

  // FormModal sends it once, says "Creating…" and shows a refusal, the free plan's limit too, over
  // the form as it was filled in.
  const onCreate = async () => {
    const alt = modelKind !== "recurrent" && modelId.startsWith("alt:");
    const fleet = await createFleet(
      name.trim(), alt ? modelId.slice(4) : modelId, modelKind === "recurrent" ? "recurrent" : alt ? "alt" : "life");
    navigate(`/forecasts/${fleet.id}`);
  };

  const confirm = useConfirm();
  // Escape, ×, the overlay or Cancel with a name typed asks first, so a stray
  // Escape doesn't lose it; with nothing typed it just closes.
  const closeCreate = async () => {
    if (name.trim() && !(await confirm({
      title: "Discard this new forecast?",
      body: `"${name.trim()}" isn't created yet.`,
      confirmLabel: "Discard",
      cancelLabel: "Keep editing",
    }))) return;
    setName("");
    setModelId("");
    setModalOpen(false);
  };
  const onDelete = async (f) => {
    if (!(await confirm(deleteOrRemoveConfirm(f, "forecast", { name: itemName(f) })))) return;
    try {
      await deleteFleet(f.id);
      refresh();
    } catch (err) {
      setError(err.message);
    }
  };

  const pathOf = (id) => `/forecasts/${id}`;
  const newForecast = <button onClick={() => openCreate()}><PlusIcon /> New forecast</button>;

  return (
    <div className="app">
      <SectionHeader
        title="Forecasts"
        purpose={has.maintenance
          ? "How many failures (or warranty returns) to expect: fleets from your fitted models, position classes from their own history."
          : "How many failures (or warranty returns) a fleet will see over a horizon, from your fitted models."}
        help={HELP}
        primary={newForecast}
      />

      {error && <Callout tone="danger">{error}</Callout>}
      <StorageCapNotice kind="fleets" one="fleet forecast" many="fleet forecasts" rows={fleets} />

      {/* The fleets are the page's list, on the page (ListPage.md); with Maintenance the position
          classes follow as a second list, a Section of their own. */}
        {ticked.length > 0 && !comparing && (
          <div className="fleet-bulk-bar" data-testid="fleet-compare-bar">
            <b>{ticked.length} ticked</b>
            <span className="text-muted m-0">
              {ticked.length < 2 ? "Tick another forecast to compare them." : `Compare up to ${MAX_COMPARE} side by side.`}
            </span>
            <button className="sm" disabled={ticked.length < 2} onClick={() => setComparing(true)}>
              Compare {ticked.length}
            </button>
            <button className="secondary sm" onClick={() => setTicked([])}>Clear</button>
          </div>
        )}
        {comparing && ticked.length >= 2 && (
          <FleetCompare ids={ticked} onClear={() => { setComparing(false); setTicked([]); }} />
        )}
        <SectionList
          loadError={loadError}
          onRetry={refresh}
          rows={fleets}
          noun={["forecast", "forecasts"]}
          help={HELP}
          empty={{
            title: "No fleet forecasts yet",
            body: "Create one from a saved model, for items replaced or repaired when they fail, and list the items you have in service.",
            action: newForecast,
          }}
          head={[
            <th key="c" style={{ width: 36 }}><span className="sr-only">Compare</span></th>,
            <th key="f" style={{ width: "34%" }}>Forecast</th>,
            <th key="i" className="lib-opt" style={{ width: 80 }}>Items</th>,
            <th key="e">Expected failures</th>,
            <th key="u" className="lib-opt">Updated</th>,
            <th key="a"><span className="sr-only">Actions</span></th>,
          ]}
          render={(f) => (
            <tr key={f.id} className="is-clickable" onClick={rowOpen(navigate, pathOf(f.id))}>
              <td className="fleet-items-sel lib-pick" onClick={(e) => e.stopPropagation()}>
                <Checkbox checked={ticked.includes(f.id)} onChange={() => { tick(f.id); setComparing(false); }}
                       aria-label={`Compare ${itemName(f)}`} title="Tick 2–4 forecasts to compare them" />
              </td>
              <td>
                <div className="lib-name">
                  <RowLink to={pathOf(f.id)}>{itemName(f)}</RowLink>
                  {f.shared_by && <Chip title={`Shared by ${f.shared_by}`}>Shared</Chip>}
                </div>
              </td>
              <td className="lib-n lib-opt">{f.n_items}</td>
              <td className="lib-n">{expectedCell(f)}</td>
              <td className="text-muted sm lib-opt">{relativeTime(f.updated_at || f.created_at)}</td>
              <RowActions item={f} to={pathOf(f.id)} onDelete={() => onDelete(f)} />
            </tr>
          )}
        />

      <ClassForecastList />

      {modalOpen && full && (
        <CapDialog title="New fleet forecast" onClose={closeCreate}><NewCapNotice kind="fleets" hit={full} /></CapDialog>
      )}
      {modalOpen && !full && (
        <FormModal
          title="New fleet forecast"
          onClose={closeCreate}
          submitLabel="Create forecast"
          pendingLabel="Creating…"
          canSubmit={!!name.trim() && !!modelId}
          missing={!name.trim() ? "Name the forecast to create it." : !modelId ? "Choose the model to forecast with." : ""}
          submitOnEnter
          onSubmit={onCreate}
        >
          <NewCapNotice kind="fleets" hit={null} />
          <LastPlaceNote last={last} />
          <Field label="Name">
            <TextInput
              autoFocus
              value={name}
              placeholder="e.g. Delivery trucks — bearings, next 12 months"
              onChange={(e) => setName(e.target.value)}
            />
          </Field>
          <Field as="fieldset" label="What happens when one fails">
            <ChoiceChips
              label="What happens when one fails"
              value={modelKind}
              onChange={(v) => { if (v) { setModelKind(v); setModelId(""); } }}
              options={[
                { value: "life", label: "Replaced or swapped" },
                { value: "recurrent", label: "Repaired in place" },
              ]}
            />
            <p className="text-muted xs m-0" data-testid="forecast-fails-help">
              {modelKind === "recurrent"
                ? "The same item is repaired and runs on, so its repeat failures are counted. Uses a repairable model."
                : "Another one goes in: a new one, or one from a pool while the failed one is repaired (its spares card has the repair turnaround). Uses a life, regression or ALT model."}
            </p>
          </Field>
          <Field label={modelKind === "recurrent" ? "Repairable model to forecast with" : "Life model to forecast with"}>
            <Select
              value={modelId}
              onChange={setModelId}
              placeholder="Choose a saved model…"
              options={modelKind === "recurrent" ? recurrentModels : models}
            />
          </Field>
          {modelKind !== "recurrent" && (
            <p className="text-muted sm m-0">
              Know the life already?{" "}
              <Link to={paramsPath(name)}>Enter its shape and scale</Link>, or{" "}
              <Link to={paramsPath(name, { life: "rate" })}>a failure rate</Link>, then come back here with it chosen.
            </p>
          )}
          <p className="text-muted m-0">
            {modelKind === "recurrent"
              ? `The forecast counts each item's repeat failures from its age (time since new) under this model — fit one under Modelling › Models › Repairable first if you don't have one yet.${hiddenCovariate ? ` ${hiddenCovariate} covariate model${hiddenCovariate === 1 ? " isn't" : "s aren't"} listed: a forecast can't use one yet, as items carry no covariate values.` : ""} Name items as the model's systems to use each one's own history.`
              : `The forecast evaluates this model at each item's age (and, for a regression or ALT model, at each item's own conditions) — fit one under Models first if you don't have one yet.${notListed ? ` ${notListed}` : ""}`}
          </p>
        </FormModal>
      )}
    </div>
  );
}
