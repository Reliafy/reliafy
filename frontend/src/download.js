// Handing the browser a file to save: a link with a `download` name, clicked
// for the user. One home for the pages that export a CSV, a script, a PDF or
// a picture. Each caller says how, so a page keeps doing exactly what it did:
//
//   append         put the link in the page for the click and take it out
//                  straight after (some browsers only follow a link that is in
//                  the page); without it the link is clicked where it is
//   revokeAfterMs  when the blob's address is let go: after that many
//                  milliseconds (time for the download to start, or for a tab
//                  opened from it to read it); null lets it go at once
//
// The order is always: make the address, make the link, name it, (append,)
// click, (remove,) then let the address go.

// Save what an address the caller already has points at (a picture's data
// URL, a blob's address the caller looks after itself).
export function saveUrl(href, filename, { append = false } = {}) {
  const a = document.createElement("a");
  a.href = href;
  a.download = filename;
  if (append) document.body.appendChild(a);
  a.click();
  if (append) a.remove();
}

// Save a blob as a file.
export function saveBlob(blob, filename, { append = false, revokeAfterMs = null } = {}) {
  const url = URL.createObjectURL(blob);
  saveUrl(url, filename, { append });
  if (revokeAfterMs == null) URL.revokeObjectURL(url);
  else setTimeout(() => URL.revokeObjectURL(url), revokeAfterMs);
}
