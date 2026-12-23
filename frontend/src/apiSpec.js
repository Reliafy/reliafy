// The API docs page's live tool list, read from the server's OpenAPI spec
// (GET /api/v1/openapi.json) so the page never falls behind the tools.

// Tools only some accounts have (Reliafy Maintenance) aren't listed publicly:
// the page says they exist and who gets them.
const HIDDEN = /^maintenance_/;

const MAX = 180;

// A description's first sentence, at most MAX characters (cut at a word, with "…").
export function oneLine(text) {
  let s = String(text || "").replace(/\s+/g, " ").trim();
  const cut = s.search(/[.?](\s|$)/);
  if (cut !== -1) s = s.slice(0, cut + 1);
  if (s.length <= MAX) return s;
  const head = s.slice(0, MAX);
  const space = head.lastIndexOf(" ");
  return `${(space > MAX / 2 ? head.slice(0, space) : head).replace(/[\s,;:(–—-]+$/, "")}…`;
}

/** The tools in an OpenAPI spec from /api/v1/openapi.json, in the spec's order:
 * ``[{ name, scope, actions: [{ action, path, summary, text, required, optional, pro, heavy }] }]``:
 * ``summary`` its first sentence in one line, ``text`` all it says.
 * ``action`` is null for a tool without actions (POST /api/v1/{tool}). The
 * API-only operations (tag ``rest_only``) and Maintenance tools are left out. */
export function toolsFromSpec(spec) {
  const tools = new Map();
  for (const [path, ops] of Object.entries((spec && spec.paths) || {})) {
    const op = ops && ops.post;
    if (!op || op["x-reliafy-rest-only"] || !op["x-reliafy-tool"]) continue;
    const name = op["x-reliafy-tool"];
    if (HIDDEN.test(name)) continue;
    const schema = op.requestBody?.content?.["application/json"]?.schema || {};
    const args = Object.keys(schema.properties || {});
    const required = (schema.required || []).filter((a) => args.includes(a));
    if (!tools.has(name)) tools.set(name, { name, scope: op["x-reliafy-scope"] || "write", actions: [] });
    tools.get(name).actions.push({
      action: op["x-reliafy-action"] || null,
      path,
      summary: oneLine(op.description || op.summary),
      text: String(op.description || op.summary || "").replace(/\s+/g, " ").trim(),
      required,
      optional: args.filter((a) => !required.includes(a)),
      pro: Boolean(op["x-reliafy-pro-only"]),
      heavy: Boolean(op["x-reliafy-heavy"]),
    });
  }
  return [...tools.values()];
}

/** How many actions the list holds (a tool without actions counts as one). */
export function countActions(tools) {
  return tools.reduce((n, t) => n + t.actions.length, 0);
}

/** The tools with only the actions that say every word of ``q`` (in their name, text or arguments), those
 * named so first; a tool with none drops out. All of them, untouched, with nothing typed. */
export function searchActions(tools, q) {
  const words = String(q || "").toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return tools;
  const has = (text) => words.every((w) => text.toLowerCase().includes(w));
  return tools.map((t) => {
    const actions = t.actions.filter((a) => has([t.name, a.action || "", a.text, ...a.required, ...a.optional].join(" ")));
    const named = (a) => (has(`${t.name}.${a.action || ""}`) ? 0 : 1);
    return { ...t, actions: actions.map((a, i) => [a, i]).sort((x, y) => named(x[0]) - named(y[0]) || x[1] - y[1]).map(([a]) => a) };
  }).filter((t) => t.actions.length);
}
