import {formatMoney} from './format';
import {openPrintableDocument} from './printable_document';

export type ProvisionalReceipt = {
  operationId: string;
  queuedAt: string;
  lines: {child: string; classLabel?: string; labels: string[]; amount: string; currency: 'CDF' | 'USD'}[];
};

export function openProvisionalReceipt(receipt: ProvisionalReceipt, schoolName: string, print: boolean): boolean {
  return openPrintableDocument('Reçu provisoire', add => {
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
  }, print);
}
