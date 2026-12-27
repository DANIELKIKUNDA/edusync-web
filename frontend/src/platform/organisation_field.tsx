import React, {useEffect, useState} from 'react';
import {listOrganisations, type OrganisationRow} from './organisations_api';

/** In « Nouvelle école »: one optional question. */
export function OrganisationField({token, value, onChange}: {token: string; value: string; onChange: (id: string) => void}) {
  const [rows, setRows] = useState<OrganisationRow[]>([]);
  useEffect(() => { let alive = true; listOrganisations(token).then(r => { if (alive) setRows(r.items.filter(o => o.status === 'ACTIVE')); }).catch(() => undefined); return () => { alive = false; }; }, [token]);
  if (rows.length === 0) return null;
  return <fieldset><legend>Organisation (facultatif)</legend><div className="sc-field"><label htmlFor="sf-organisation">Appartient-elle à une organisation ?</label>
    <select id="sf-organisation" value={value} onChange={e => onChange(e.target.value)}><option value="">Non, elle est seule</option>{rows.map(o => <option key={o.id} value={o.id}>{o.name}</option>)}</select></div></fieldset>;
}
