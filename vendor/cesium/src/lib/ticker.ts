/**
 * setInterval that keeps running in background tabs. Browsers slow page timers in hidden tabs to as little as
 * once a minute, which made live games drop players; timers inside a worker aren't slowed that way.
 */
export function every(ms: number, fn: () => void): () => void {
  try {
    const src = `let t=null;onmessage=e=>{clearInterval(t);if(e.data>0)t=setInterval(()=>postMessage(0),e.data)}`;
    const url = URL.createObjectURL(new Blob([src], { type: 'text/javascript' }));
    const w = new Worker(url);
    URL.revokeObjectURL(url);
    w.onmessage = () => fn();
    w.postMessage(ms);
    return () => { w.postMessage(0); w.terminate(); };
  } catch {
    const t = window.setInterval(fn, ms);
    return () => window.clearInterval(t);
  }
}
