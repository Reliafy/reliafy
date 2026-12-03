import { useEffect, useState } from "react";
import ImportPane from "./ImportPane.jsx";
import Select from "./Select.jsx";
import ExcelSheetPicker, { useExcelInspection } from "./ExcelSheetPicker.jsx";
import SheetColumnMapper, { mappingComplete } from "./SheetColumnMapper.jsx";
import { downloadRbdTemplate, excelTable, importRbdFile } from "../api.js";
import { formatCount } from "../format.js";
import Loading from "./ui/Loading.jsx";
import Callout from "./ui/Callout.jsx";

const BLOCK_SHEETS = /^(blocks?|components?|rbd|diagram)$/i;
const LINK_SHEETS = /^(connections?|links|edges|arrows|wiring)$/i;
const SKIP_SHEETS = /^(readme|read me|instructions|notes|help|about)$/i;
const NO_LINKS = "";

// An Excel workbook that isn't laid out like the RBD template: say which sheet
// holds the blocks and which columns mean what (and, optionally, which sheet
// lists the connections), then import it through the regular RBD importer.
// It replaces the RBD list at its full width (ImportPane: a TablePane, not a
// dialog), × or Esc back to the list; ``phone``: it takes the screen.
export default function RbdExcelImportPane({ file, message, onClose, onImported, phone = false }) {
  const { inspection, error: inspectError, loading } = useExcelInspection(file);
  const [step, setStep] = useState("sheet"); // sheet | map
  const [blocksSel, setBlocksSel] = useState(null);
  const [blocks, setBlocks] = useState(null); // table response
  const [blockMap, setBlockMap] = useState({});
  const [linkSheet, setLinkSheet] = useState(NO_LINKS);
  const [links, setLinks] = useState(null);
  const [linkMap, setLinkMap] = useState({});
  // What couldn't be read besides the step's own send (the connections sheet, the template):
  // the send's refusal is ImportPane's.
  const [readError, setReadError] = useState(null);
  const sheets = inspection?.sheets || [];

  useEffect(() => {
    if (!sheets.length) return;
    const usable = sheets.filter((s) => s.rows > 0 && !SKIP_SHEETS.test(s.name.trim()));
    const first = usable.find((s) => BLOCK_SHEETS.test(s.name.trim())) || usable[0] || sheets[0];
    setBlocksSel({ sheet: first.name, headerRow: first.guessed_header_row });
    const linkGuess = usable.find((s) => s.name !== first.name && LINK_SHEETS.test(s.name.trim()));
    setLinkSheet(linkGuess ? linkGuess.name : NO_LINKS);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inspection]);

  // Connections sheet table (header row = its guess).
  useEffect(() => {
    if (step !== "map" || !linkSheet) { setLinks(null); return undefined; }
    let live = true;
    const s = sheets.find((x) => x.name === linkSheet);
    excelTable(file, linkSheet, s?.guessed_header_row, "rbd_connections")
      .then((t) => { if (live) { setLinks(t); setLinkMap(t.guess || {}); } })
      .catch((e) => { if (live) { setLinks(null); setReadError(e.message); } });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [step, linkSheet, file]);

  const toMapping = async () => {
    setReadError(null);
    const t = await excelTable(file, blocksSel.sheet, blocksSel.headerRow, "rbd_blocks");
    setBlocks(t);
    setBlockMap(t.guess || {});
    if (linkSheet === blocksSel.sheet) setLinkSheet(NO_LINKS);
    setStep("map");
  };

  const blocksOk = blocks && mappingComplete(blocks.fields, blockMap, ["id", "label"]);
  const linksOk = !linkSheet || (links && mappingComplete(links.fields, linkMap));

  const doImport = async () => {
    setReadError(null);
    const mapping = {
      blocks: { sheet: blocks.sheet, header_row: blocks.header_row, mapping: blockMap },
      connections: linkSheet && links
        ? { sheet: links.sheet, header_row: links.header_row, mapping: linkMap }
        : null,
    };
    onImported(await importRbdFile(file, mapping));
  };

  const sheetStep = step === "sheet";
  let missing = null;
  if (sheetStep && !blocksSel) missing = "Wait for the workbook to be read, then pick the blocks sheet.";
  else if (!sheetStep && !blocksOk) missing = "Map an ID or a name column for the blocks to import.";
  else if (!sheetStep && !linksOk) missing = "Map the connections sheet's columns, or choose None.";

  return (
    <ImportPane title="Import an RBD" subject={file.name} phone={phone} dirty step={step} className="rbd-import"
               submitLabel={sheetStep ? "Next: map columns" : "Import diagram"} pendingLabel={sheetStep ? "Reading…" : "Importing…"}
               canSubmit={sheetStep ? !!blocksSel : !!(blocksOk && linksOk)} missing={missing}
               onBack={sheetStep ? null : () => setStep("sheet")}
               onClose={onClose} onSubmit={sheetStep ? toMapping : doImport}>
      {step === "sheet" && (
        <div className="fit-step">
          <p className="text-muted import-pane-intro">
            {message || "This workbook isn't laid out like Reliafy's RBD template."} Pick the sheet that lists
            the blocks (one row per block) and its header row, then map its columns.{" "}
            <button type="button" className="link" onClick={() => downloadRbdTemplate().catch((e) => setReadError(e.message))}>
              Download the template
            </button>
          </p>
          {loading && <Loading inline as="p" label="Reading the workbook…" />}
          {inspectError && <Callout tone="danger">{inspectError}</Callout>}
          {inspection && blocksSel && (
            <ExcelSheetPicker inspection={inspection} value={blocksSel} onChange={setBlocksSel} sheetLabel="Blocks sheet" />
          )}
        </div>
      )}

      {step === "map" && blocks && (
        <div className="fit-step">
          <div className="xl-rbd-section">
            <p className="text-muted import-pane-lead">
              <b>{blocks.sheet}</b> · {formatCount(blocks.n_rows)} rows. Each block needs an ID or a name, and (unless it's a k-of-n node) a failure distribution
              with its parameters — Weibull (alpha, beta), Exponential (failure rate or MTTF),
              Lognormal / Normal (mu, sigma), Gamma, LogLogistic, Gumbel, Logistic, Rayleigh.
            </p>
            <SheetColumnMapper fields={blocks.fields} columns={blocks.columns} mapping={blockMap}
                               onChange={setBlockMap} rows={blocks.rows} requireOneOf={["id", "label"]}
                               collapsed={["Repair", "Type extras"]} />
          </div>
          <div className="xl-rbd-section">
            <div className="ds-section-h">Connections sheet</div>
            <label className="xl-inline">
              <span>Connections sheet</span>
              <Select
                value={linkSheet}
                onChange={setLinkSheet}
                options={[
                  { value: NO_LINKS, label: "None — use Feeds / Fed by columns (or connect in series)" },
                  ...sheets.filter((s) => s.name !== blocks.sheet && s.rows > 0).map((s) => ({ value: s.name, label: s.name })),
                ]}
              />
            </label>
            {linkSheet && links && (
              <SheetColumnMapper fields={links.fields} columns={links.columns} mapping={linkMap}
                                 onChange={setLinkMap} rows={links.rows} />
            )}
            <p className="text-muted m-0">
              Blocks with nothing feeding them connect from the diagram's input; blocks feeding nothing
              connect to its output.
            </p>
          </div>
        </div>
      )}
      {readError && <Callout tone="danger">{readError}</Callout>}
    </ImportPane>
  );
}
