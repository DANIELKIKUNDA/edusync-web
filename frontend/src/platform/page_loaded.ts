/** Runs once the page is loaded, even when this code itself arrives after the « load » event (entry.ts loads the
 *  application in a second step: a plain listener would then never run, and the offline copy never install). */
export function whenPageLoaded(run: () => void): void {
  if (document.readyState === 'complete') run();
  else window.addEventListener('load', run, {once: true});
}
