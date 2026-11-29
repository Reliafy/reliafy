import { useAppConfig } from "../ConfigProvider.jsx";
import "./NoticeBanner.css";

const GLYPH = { info: "i", warning: "!", danger: "✕" };

// Notices this deployment wants everyone to see (GET /api/config `notices`,
// from installed extensions): one line each above the app, the colour of its
// level plus a glyph, since colour alone doesn't carry meaning.
export default function NoticeBanner() {
  const { notices } = useAppConfig();
  if (!Array.isArray(notices) || notices.length === 0) return null;
  return notices.map((n) => (
    <div key={n.id} className={`notice-banner notice-${n.level || "info"}`} role="status">
      <span className="notice-glyph" aria-hidden="true">{GLYPH[n.level] || GLYPH.info}</span>
      <span>{n.text}</span>
    </div>
  ));
}
