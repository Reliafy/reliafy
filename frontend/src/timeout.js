// A request that gives up: `run(signal)` is aborted after `ms`, and the promise
// rejects with a TimedOut carrying `message` (what to tell the user). Use it
// where a button says "Making…" and a stuck request would leave it there.
export class TimedOut extends Error {
  constructor(message) {
    super(message);
    this.name = "TimedOut";
  }
}

export function withTimeout(run, ms, message = "This took too long. Try again.") {
  const ctl = new AbortController();
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => { ctl.abort(); reject(new TimedOut(message)); }, ms);
  });
  return Promise.race([Promise.resolve().then(() => run(ctl.signal)), late]).finally(() => clearTimeout(timer));
}
