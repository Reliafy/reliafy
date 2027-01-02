// The Share box changed what somebody outside can read (a link made or revoked, the time a diagram's page
// shows): the page under it asks again, so what it says about that isn't out of date.
const EVENT = "reliafy:shared";

export const sharedChanged = () => window.dispatchEvent(new Event(EVENT));

export function onSharedChanged(hear) {
  window.addEventListener(EVENT, hear);
  return () => window.removeEventListener(EVENT, hear);
}
