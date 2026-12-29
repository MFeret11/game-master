// Tells the server about errors on this page, for its problem log (gamemaster/problems.py).
//
// Every page loads this first, as a plain script and not a module: then it also hears about a
// module that didn't load.
{
  const MOST = 5;                // from one page: an error on every frame shouldn't fill the log
  let told = 0;

  const tell = (problem) => {
    if (told++ >= MOST) return;
    const body = JSON.stringify({ page: location.pathname, problem: String(problem) });
    navigator.sendBeacon("/api/problem", new Blob([body], { type: "application/json" }));   // sent even as the page closes
  };

  addEventListener("error", (/** @type {any} */ e) => {
    if (e instanceof ErrorEvent) return tell(`${e.message} (${e.filename}:${e.lineno})`);
    tell(`didn't load: ${e.target.src || e.target.href}`);   // a script, a style or a picture
  }, true);
  addEventListener("unhandledrejection", (e) => tell(e.reason?.stack || e.reason));
}
