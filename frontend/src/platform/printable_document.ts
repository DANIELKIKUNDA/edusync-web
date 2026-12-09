export function openPrintableDocument(
  title: string,
  render: (add: (tag: string, value: string, parent?: HTMLElement) => HTMLElement) => void,
  print: boolean,
): boolean {
  const popup = window.open('', '_blank');
  if (!popup) return false;
  popup.opener = null;
  const doc = popup.document;
  doc.documentElement.lang = 'fr';
  doc.title = title;
  const style = doc.createElement('style');
  style.textContent = 'body{font:16px system-ui;margin:1.25rem;color:#152235;overflow-wrap:anywhere}h1{font-size:1.45rem}h2{font-size:1.1rem}table{width:100%;border-collapse:collapse}caption{text-align:left}th,td{text-align:left;vertical-align:top;padding:.45rem;border-bottom:1px solid #cad2df}tr{break-inside:avoid}button{min-height:44px;padding:0 1rem}@media print{button{display:none}body{margin:0}}';
  doc.head.append(style);
  const add = (tag: string, value: string, parent: HTMLElement = doc.body) => {
    const el = doc.createElement(tag);
    el.textContent = value;
    parent.append(el);
    return el;
  };
  render(add);
  const button = add('button', 'Imprimer');
  button.addEventListener('click', () => popup.print());
  if (print) popup.requestAnimationFrame(() => popup.print());
  return true;
}
