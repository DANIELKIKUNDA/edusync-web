/* « Recevoir l’alerte sur ce téléphone »: one press, offered only while this device does not ring yet. */
import React, {useEffect, useState} from 'react';
import {toast} from 'sonner';
import {pushConfig, pushDevices} from '../messaging_api';
import {enablePush, pushSupport, rememberedSubscription} from '../push_client';
import {friendlyError} from './errors';
import {OnlineActionButton} from './online_action';
import './ring_me.css';

const LATER = 'edusync.ring.later:', WEEK = 7 * 86_400_000;
const postponed = (scope: string) => { try { return Date.now() - Number(localStorage.getItem(LATER + scope) || 0) < WEEK; } catch { return false; } };

/** `scope`: "platform" or the school's id. With `later`, the person may put the offer off for a week. */
export function RingMe({token, scope = 'platform', later = false, title = 'Soyez prévenu tout de suite', text, done}: {token: string; scope?: string; later?: boolean; title?: string; text: string; done: string}) {
  const platform = scope === 'platform';
  const [offered, setOffered] = useState(false), [busy, setBusy] = useState(false);
  useEffect(() => {
    let on = true; const s = pushSupport();
    if (s.supported && s.permission !== 'denied' && !(later && postponed(scope))) Promise.all([pushConfig(token, platform), pushDevices(token, platform)]).then(([cfg, devices]) => {
      const mine = rememberedSubscription(scope);
      if (on) setOffered(cfg.provider !== 'disabled' && !(mine && devices.items.some(d => d.id === mine)));
    }).catch(() => undefined);
    return () => { on = false; };
  }, [token, scope]);
  if (!offered) return null;
  const press = async () => {
    setBusy(true);
    try { await enablePush(token, scope, platform); setOffered(false); toast.success(done); }
    catch (e) { toast.error(friendlyError(e)); } finally { setBusy(false); }
  };
  return <div className="ring-me"><p><b>{title}</b><br/>{text}</p><div>
    <OnlineActionButton type="button" className="sc-btn sc-btn-primary" disabled={busy} onClick={() => void press()}>{busy ? 'Un instant…' : 'Activer l’alerte'}</OnlineActionButton>
    {later && <button type="button" className="sc-btn sc-btn-ghost" onClick={() => { try { localStorage.setItem(LATER + scope, String(Date.now())); } catch { /* private mode */ } setOffered(false); }}>Plus tard</button>}</div></div>;
}
