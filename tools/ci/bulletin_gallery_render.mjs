// The bulletins of bulletin_gallery.py as pictures, six on a sheet, to be looked at. Run from frontend/: node ../tools/ci/bulletin_gallery_render.mjs <folder>
import {createServer} from 'node:http'; import {readdirSync, readFileSync, writeFileSync} from 'node:fs'; import {createRequire} from 'node:module'; import {join} from 'node:path';
const {chromium} = createRequire(join(process.cwd(), 'package.json'))('playwright'), dir = process.argv[2], files = readdirSync(dir).filter(f => f.endsWith('.pdf')).sort();
const server = createServer((q, r) => { try {
  if (q.url === '/') { r.setHeader('content-type', 'text/html'); return r.end('<body style="margin:0;display:grid;grid-template-columns:repeat(3,660px);background:#999;gap:6px;width:1992px"></body>'); }
  const lib = q.url.startsWith('/lib/'), body = readFileSync(lib ? join('node_modules/pdfjs-dist/build', q.url.slice(5)) : join(dir, decodeURIComponent(q.url.slice(1))));
  r.setHeader('content-type', lib ? 'text/javascript' : 'application/pdf'); r.end(body); } catch { r.statusCode = 404; r.end(); } }).listen(0);
const browser = await chromium.launch(process.env.ROBOT_CHROME ? {executablePath: process.env.ROBOT_CHROME} : {}), page = await browser.newPage({viewport: {width: 1992, height: 1000}});
for (const stage of ['semestre1', 'annee']) {
  const of = files.filter(f => f.includes(stage));
  for (let i = 0; i < of.length; i += 6) {
    await page.goto(`http://127.0.0.1:${server.address().port}/`);
    await page.evaluate(async names => { const L = await import('/lib/pdf.min.mjs'); L.GlobalWorkerOptions.workerSrc = '/lib/pdf.worker.min.mjs';
      for (const n of names) { const doc = await L.getDocument('/' + n).promise, p = await doc.getPage(1), v0 = p.getViewport({scale: 1}), v = p.getViewport({scale: 660 / v0.width}), box = document.createElement('div'), c = document.createElement('canvas');
        box.style.cssText = 'font:700 22px sans-serif;background:#fff'; box.append(n.split('-')[0], c); c.width = v.width; c.height = v.height; document.body.append(box); await p.render({canvasContext: c.getContext('2d'), canvas: c, viewport: v}).promise; } }, of.slice(i, i + 6));
    writeFileSync(join(dir, `planche-${stage}-${String(i / 6 + 1).padStart(2, '0')}.jpg`), await page.screenshot({fullPage: true, type: 'jpeg', quality: 72}));
  }
}
console.log(files.length, 'bulletins en images'); await browser.close(); server.close();
