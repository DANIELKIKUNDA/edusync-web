import {formatMoney} from './format';

export type ProvisionalReceipt = {
  operationId: string;
  queuedAt: string;
  lines: {child: string; classLabel?: string; labels: string[]; amount: string; currency: 'CDF' | 'USD'}[];
};

export function openProvisionalReceipt(receipt: ProvisionalReceipt, schoolName: string, print: boolean): boolean {
  const popup = window.open('', '_blank');
  if (!popup) return false;
  popup.opener = null;
  const doc = popup.document;
  doc.documentElement.lang = 'fr';
  doc.title = 'Reçu provisoire';
  const style = doc.createElement('style');
  style.textContent = 'body{font:16px system-ui;margin:1.25rem;color:#152235;overflow-wrap:anywhere}h1{font-size:1.45rem}h2{font-size:1.1rem}button{min-height:44px;padding:0 1rem}@media print{button{display:none}body{margin:0}}';
  doc.head.append(style);
  const add = (tag: string, value: string) => {
    const el = doc.createElement(tag);
    el.textContent = value;
    doc.body.append(el);
    return el;
  };
  add('h1', 'Reçu provisoire');
  if (schoolName) add('p', schoolName);
  add('p', 'Paiement enregistré sur cet appareil. Reçu officiel disponible après synchronisation.');
  add('p', `Référence locale ${receipt.operationId}`);
  add('p', new Date(receipt.queuedAt).toLocaleString('fr-FR'));
  for (const line of receipt.lines) {
    add('h2', [line.child, line.classLabel].filter(Boolean).join(' · '));
    if (line.labels.length) add('p', line.labels.join(' · '));
    add('p', `Montant reçu ${formatMoney(line.amount, line.currency)}`);
  }
  const button = add('button', 'Imprimer');
  button.addEventListener('click', () => popup.print());
  if (print) popup.requestAnimationFrame(() => popup.print());
  return true;
}
