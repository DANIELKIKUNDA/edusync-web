import React, {useEffect, useState} from 'react';
import {ownOrganisation, type OwnOrganisation} from './platform/organisations_api';
import {SubjectList} from './platform/subject_list';

/** School settings · « Votre organisation ». A school alone sees nothing here: its settings are exactly as before. */
export function OwnOrganisationCard({token}: {token: string}) {
  const [own, setOwn] = useState<OwnOrganisation | null>(null);
  useEffect(() => { const ctl = new AbortController(); ownOrganisation(token, ctl.signal).then(setOwn).catch(() => undefined); return () => ctl.abort(); }, [token]);
  if (!own?.attached) return null;
  return <section className="settingsPanel" aria-labelledby="own-org"><h3 id="own-org">Votre organisation : {own.name}</h3>
    <p>{own.kind_label} · depuis le {new Date(own.since).toLocaleDateString('fr-FR')}. Voici ce qu’elle voit de votre école. Elle ne modifie rien : votre école garde sa gestion.</p>
    {own.suspended && <p>Son espace est suspendu pour le moment : elle ne voit rien.</p>}
    <SubjectList subjects={own.subjects}/></section>;
}
