import React from 'react';
import {formatMoney} from './platform/format';
import './cash_movement_details.css';

type MovementDetails = {
  createdAt: string;
  reference?: string;
  description: string;
  amount: string;
  currency: string;
  party?: string | null;
  classLabel?: string | null;
  cashier?: string | null;
  reason?: string | null;
  allocation?: string | null;
  pending?: boolean;
  reversed?: boolean;
};

export function CashMovementDetails(movement: MovementDetails) {
  const fields = [
    ['Opération', movement.description],
    ['Référence', movement.reference],
    ['Date et heure', new Date(movement.createdAt).toLocaleString('fr-FR')],
    ['Élève ou tiers', movement.party],
    ['Classe', movement.classLabel],
    ['Montant', formatMoney(movement.amount, movement.currency)],
    ['Caissier', movement.cashier],
    ['Motif', movement.reason],
    ['Ventilation', movement.allocation],
    ['Statut', movement.pending ? 'En attente de synchronisation' : movement.reversed ? 'Contre-opération enregistrée' : undefined],
  ];
  return <details className="cashMovementDetails">
    <summary>Détail du mouvement</summary>
    <dl>{fields.filter(([, value]) => value).map(([label, value]) =>
      <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>
  </details>;
}
