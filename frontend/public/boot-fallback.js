// Boot safety net (2026-10-24; owner, 2026-12-28: « EduSync doit toujours s'ouvrir »). The static boot screen of index.html is
// removed by the app (platform/boot.ts::dismissBoot) as soon as its code runs, with or without network. It can only still be
// there when the CODE itself is not on this device: a first opening without network, or a download cut halfway. Then: calm
// words, and EduSync tries again by itself. Never a token or a URL in the logs.
(function () {
  var SLOW_MS = 15000, GIVE_UP_MS = 60000, RETRY_MS = 5000;
  // Reload asked by « Mettre à jour » (platform/updates.ts): say so on the boot screen instead of a silent dark screen.
  try {
    if (sessionStorage.getItem('edusync.just-updated') !== null) {
      var line = document.querySelector('#edusync-boot .staticBootLine');
      if (line) { var p = document.createElement('span'); p.textContent = 'Installation de la mise à jour…'; p.setAttribute('style', 'font-size:13.5px;color:rgba(255,255,255,.78)'); line.parentNode.appendChild(p); }
    }
  } catch (e) { /* sessionStorage unavailable */ }
  var missing = false, trying = false;
  function stillBooting() {
    var el = document.getElementById('edusync-boot');
    return el && !el.classList.contains('out') ? el : null;
  }
  function wait(reason) {
    var el = stillBooting();
    if (!el) return;
    if (reason !== 'slow') missing = true;
    if (!el.getAttribute('data-waiting')) {
      el.setAttribute('data-waiting', reason);
      try { console.info('edusync.boot', {stage: 'waiting', result: reason, online: navigator.onLine}); } catch (e) { /* console unavailable */ }
      el.innerHTML =
        '<div class="staticBootCore" style="max-width:320px;padding:0 24px;text-align:center">' +
        '<img class="staticBootMark" src="/icons/edusync-mark.svg" alt="" width="64" height="64" style="width:64px;height:64px"/>' +
        '<span class="staticBootName" style="font-size:20px">Encore un instant…</span>' +
        '<p style="margin:0;font-size:14.5px;line-height:1.5;color:rgba(255,255,255,.82)">EduSync a besoin d’Internet une seule fois, pour s’installer sur cet appareil. Il s’ouvrira tout seul dès que la connexion le permet.</p>' +
        '<div class="staticBootLine"><i></i></div>' +
        '<button type="button" id="edusync-boot-retry" style="min-height:46px;padding:0 28px;border:0;border-radius:12px;background:#2f7bff;color:#fff;font:inherit;font-size:15px;font-weight:700;cursor:pointer">Réessayer</button>' +
        '</div><div class="staticBootSign">from VolcanoTech</div>';
      document.getElementById('edusync-boot-retry').addEventListener('click', function () { location.reload(); });
    }
    if (missing) window.setTimeout(retry, RETRY_MS);
  }
  // Reload only once the server really gives the code again: never a page that reloads in a loop.
  function retry() {
    var script = document.querySelector('script[type="module"][src]');
    if (!stillBooting() || trying || !script) return;
    trying = true;
    fetch(script.src, {cache: 'no-store', credentials: 'omit'}).then(function (r) {
      trying = false;
      if (r.ok) location.reload(); else window.setTimeout(retry, RETRY_MS);
    }).catch(function () { trying = false; window.setTimeout(retry, RETRY_MS); });
  }
  window.setTimeout(function () { wait('slow'); }, SLOW_MS);         // still downloading: nothing is interrupted
  window.setTimeout(function () { wait('timeout'); }, GIVE_UP_MS);
  window.addEventListener('error', function (e) {
    var t = e && e.target;
    if (t && t.tagName === 'SCRIPT' && stillBooting()) window.setTimeout(function () { wait('script'); }, 1500);
  }, true);
  window.addEventListener('unhandledrejection', function (e) {
    if (/module script|dynamically imported module/i.test(String(e.reason && e.reason.message)) && stillBooting()) window.setTimeout(function () { wait('module'); }, 1500);
  });
  window.addEventListener('online', function () { if (missing) retry(); });
})();
