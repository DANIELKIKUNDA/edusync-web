/* « Recevoir l’alerte sur ce téléphone »: one press, offered only while this device does not ring yet. */
import React, {useEffect, useState} from 'react';
import {toast} from 'sonner';
import {pushConfig, pushDevices} from '../messaging_api';
import {enablePush, pushSupport, rememberedSubscription} from '../push_client';
import {friendlyError} from './errors';
import {OnlineActionButton} from './online_action';

export function RingMe({token}: {token: string}) {
  const [offered, setOffered] = useState(false), [busy, setBusy] = useState(false);
  useEffect(() => {
    let on = true; const s = pushSupport();
    if (s.supported && s.permission !== 'denied') Promise.all([pushConfig(token, true), pushDevices(token, true)]).then(([cfg, devices]) => {
      const mine = rememberedSubscription('platform');
      if (on) setOffered(cfg.provider !== 'disabled' && !(mine && devices.items.some(d => d.id === mine)));
    }).catch(() => undefined);
    return () => { on = false; };
  }, [token]);
  if (!offered) return null;
  const press = async () => {
    setBusy(true);
    try { await enablePush(token, 'platform', true); setOffered(false); toast.success('Ce téléphone sonnera à chaque nouvelle demande.'); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  };
  return <div className="so-ring"><p><b>Soyez prévenu tout de suite</b><br/>Cet appareil peut sonner à chaque nouvelle demande, même EduSync fermé.</p>
    <OnlineActionButton type="button" className="sc-btn sc-btn-primary" disabled={busy} onClick={() => void press()}>{busy ? 'Un instant…' : 'Activer l’alerte'}</OnlineActionButton></div>;
}
