import { STREAM_ORIGIN, authHeaders, request, workspaceHeaders } from "./core.js";

// ---- Assistant (server-side, metered) --------------------------------------

// Whether the AI is configured, which provider, and the current credit balance.
export function getAssistantInfo() {
  return request("/api/assistant/info");
}

// Advance the assistant one provider round-trip. Only the message history is
// sent — the server owns the system prompt and the tool definitions. Returns
// the native assistant message, token usage, the metered cost, and the new
// credit balance.
export function assistantStep(messages) {
  return request("/api/assistant/step", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ messages }),
  });
}

// Streaming variant of assistantStep. `onDelta(text)` fires for each chunk of
// assistant text as it's written; resolves to the final payload
// ({ message, stop_reason, usage, credit_cents, ... }) — identical to what
// assistantStep returns — so the caller can continue the tool loop. Throws on a
// non-2xx response (credit/availability errors) or a mid-stream provider error.
export async function assistantStepStream(messages, { onDelta, signal } = {}) {
  const headers = {
    "Content-Type": "application/json",
    ...workspaceHeaders(),
    ...(await authHeaders()),
  };
  const res = await fetch(STREAM_ORIGIN + "/api/assistant/stream", {
    method: "POST",
    headers,
    body: JSON.stringify({ messages }),
    signal,
  });
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    let code;
    try { const j = await res.json(); detail = j.detail || detail; code = j.code; } catch { /* non-JSON */ }
    const err = new Error(detail); err.status = res.status; err.code = code;
    throw err;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let final = null;
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      const line = frame.split("\n").find((l) => l.startsWith("data:"));
      if (!line) continue;
      let ev;
      try { ev = JSON.parse(line.slice(5).trim()); } catch { continue; }
      if (ev.type === "delta") onDelta?.(ev.text);
      else if (ev.type === "final") final = ev;
      else if (ev.type === "error") { const e = new Error(ev.detail || "Assistant error"); e.code = ev.code; throw e; }
    }
  }
  if (!final) throw new Error("The assistant stream ended without a result.");
  return final;
}
