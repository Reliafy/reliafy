// Asking how a queued job is going, the same way everywhere: first after
// 1.5 s, then a little less often each time (1.3 times the wait before), never
// less often than every 6 s. A lost job (404) or six failed asks in a row
// ends it.
export const POLL_FIRST_MS = 1500;
export const POLL_MAX_MS = 6000;
export const POLL_BACKOFF = 1.3;
export const POLL_MAX_FAILURES = 6;

// The wait before the next ask, given the wait before this one.
export function nextPollDelay(delay) {
  return Math.min(delay * POLL_BACKOFF, POLL_MAX_MS);
}

// Polls until told to stop. Returns the function that stops it (an effect's
// clean-up): after it, no callback is called again.
//   getView()      asks once; resolves with the job's view
//   onView(view)   what to do with an answer; return true when the job is over
//                  (polling stops), anything else to keep asking
//   onGiveUp(err)  the job is lost (err.status === 404) or the sixth ask in a
//                  row failed; polling has stopped
// An ask that fails less than six times in a row is tried again at the next
// wait, and an answer resets the count. An error thrown by onView counts as a
// failed ask, as it did when each page had this loop of its own.
export function pollJob(getView, onView, onGiveUp) {
  let stopped = false;
  let timer = null;
  let delay = POLL_FIRST_MS;
  let failures = 0;
  const poll = async () => {
    try {
      const view = await getView();
      if (stopped) return;
      failures = 0;
      if (onView(view) === true) return;
    } catch (err) {
      if (stopped) return;
      if (err.status === 404 || ++failures >= POLL_MAX_FAILURES) {
        onGiveUp(err);
        return;
      }
    }
    delay = nextPollDelay(delay);
    timer = setTimeout(poll, delay);
  };
  timer = setTimeout(poll, POLL_FIRST_MS);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
