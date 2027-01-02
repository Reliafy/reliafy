import { useEffect, useState } from "react";
import { getFieldReportMediaBlob } from "../api.js";
import { clockLength } from "../fieldReports.js";
import Loading from "./ui/Loading.jsx";

// What came with a request: its photos, then any sound and files (a phone's), each read with the reader's own sign-in.
export default function ReportMedia({ id, media }) {
  const of = (kind) => media.filter((m) => m.kind === kind);
  const photos = of("photo");
  return (
    <>
      {photos.length > 0 && (
        <div className="maint-photos">
          {photos.map((m) => (
            <figure key={m.id}>
              <Media reportId={id} media={m} />
              {(m.caption || m.also_on?.length > 0) && (
                <figcaption className="text-muted">{m.caption}{m.also_on?.length > 0 && ` Also on ${m.also_on.map((t) => t.name).join(", ")}.`}</figcaption>
              )}
            </figure>
          ))}
        </div>
      )}
      {of("audio").map((m, i) => (
        <div key={m.id} className="request-sound cluster">
          <span className="text-muted">Recording {i + 1}{m.duration_s ? ` (${clockLength(m.duration_s)})` : ""}</span>
          <Media reportId={id} media={m} />
        </div>
      ))}
      {of("file").map((m) => (
        <div key={m.id} className="request-sound cluster">
          <span className="text-muted">{m.name}</span>
          <Media reportId={id} media={m} />
        </div>
      ))}
    </>
  );
}

// One of them, through an object URL: a photo shown, a recording with the browser's player, a file as a link.
function Media({ reportId, media }) {
  const [src, setSrc] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let url = null;
    let alive = true;
    getFieldReportMediaBlob(reportId, media.id)
      .then((blob) => {
        url = URL.createObjectURL(blob);
        if (alive) setSrc(url);
      })
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [reportId, media.id]);
  if (failed) return <span className="text-muted">Could not be loaded.</span>;
  if (media.kind === "photo") {
    return src ? <a href={src} target="_blank" rel="noreferrer"><img src={src} alt={media.caption || "Photo from the request"} className="maint-photo" /></a>
      : <div className="maint-photo maint-photo-blank" />;
  }
  if (!src) return <Loading inline />;
  if (media.kind === "audio") return <audio controls preload="metadata" src={src} aria-label="Recording from the request" />;
  return <a href={src} target="_blank" rel="noreferrer">Open {media.name}</a>;
}
