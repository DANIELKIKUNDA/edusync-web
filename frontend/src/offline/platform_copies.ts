// La plateforme sans internet (robot hors connexion, nuit du 31/12/2026: after one tour of the modules only 7 screens of the
// platform were kept, so « Organisations », « Abonnements », « Journal d'audit »… said « pas disponible hors connexion »).
// As the school does, the platform now prepares in the background the first screen of every module its menu opens, and the
// usual filters, with the very addresses the screens ask. Kept by the same rule as any read (accounts and sessions never).
import {useEffect} from 'react';

const q = (params: Record<string, string | number | undefined>) => {
  const s = new URLSearchParams(); Object.entries(params).forEach(([k, v]) => { if (v !== undefined && v !== '') s.set(k, String(v)); });
  const t = s.toString(); return t ? `?${t}` : '';
};
const P = '/api/v1/platform';

/** The screens of each menu entry, first the one that opens, then its filters. */
export function platformScreens(menu: string[]): string[] {
  const has = (k: string) => menu.includes(k), u: string[] = [];
  if (has('dashboard')) u.push(`${P}/dashboard`);
  if (has('schools')) u.push(`${P}/schools-page${q({sort: 'name', limit: 25})}`, `${P}/school-openings${q({status: 'WAITING'})}`,
    ...['ACTIVE', 'SUSPENDED', 'DISABLED'].map(status => `${P}/schools-page${q({status, sort: 'name', limit: 25})}`),
    ...['COMPLETE', 'INCOMPLETE', 'ADMIN_PENDING', 'ADMIN_MISSING'].map(config => `${P}/schools-page${q({config, sort: 'name', limit: 25})}`),
    ...['created', 'status'].map(sort => `${P}/schools-page${q({sort, limit: 25})}`));
  if (has('organisations')) u.push(`${P}/organisations`);
  if (has('access')) u.push(`${P}/identities/filters`, `${P}/identities${q({limit: 25})}`,
    ...['ACTIVE', 'PENDING', 'SUSPENDED', 'DISABLED'].map(status => `${P}/identities${q({status, limit: 25})}`),
    ...['PLATFORM', 'SCHOOL'].map(scope => `${P}/identities${q({scope, limit: 25})}`));
  if (has('team')) u.push(`${P}/team/users${q({limit: 25})}`, `${P}/team/roles`, `${P}/team/capabilities`,
    ...['COLLABORATEUR_PLATEFORME', 'MANAGER_SYSTEME'].map(role => `${P}/team/users${q({role, limit: 25})}`),
    ...['ACTIVE', 'PENDING', 'SUSPENDED'].map(status => `${P}/team/users${q({status, limit: 25})}`));
  if (has('billing')) u.push(`${P}/billing/subscriptions${q({limit: 200})}`, `${P}/billing/invoices${q({limit: 200})}`, `${P}/billing/payments${q({limit: 100})}`,
    `${P}/billing/catalog`, `${P}/billing/trials`);
  if (has('notifications')) u.push(`${P}/notification-campaigns/authors`, `${P}/notification-campaigns${q({limit: 25})}`,
    ...['INFO', 'WARNING', 'CRITICAL'].map(severity => `${P}/notification-campaigns${q({severity, limit: 25})}`),
    ...['ACTIVE', 'EXPIRED'].map(status => `${P}/notification-campaigns${q({status, limit: 25})}`),
    ...['ALL_ACTIVE_SCHOOLS', 'SCHOOLS', 'SCHOOL_ROLE', 'SCHOOL_USER', 'PLATFORM_ALL', 'PLATFORM_ROLE', 'PLATFORM_USER'].map(target => `${P}/notification-campaigns${q({target, limit: 25})}`));
  if (has('audit')) u.push(`${P}/audit-log${q({sort: 'newest', limit: 50})}`, `${P}/audit-log${q({sort: 'oldest', limit: 50})}`,
    ...['SUCCESS', 'REJECTED', 'FAILED'].map(result => `${P}/audit-log${q({result, sort: 'newest', limit: 50})}`),
    ...['FAILURES', 'SECURITY', 'PLATFORM', 'SCHOOLS'].map(category => `${P}/audit-log${q({category, sort: 'newest', limit: 50})}`));
  if (has('diagnostics')) u.push(`${P}/system/health`, `${P}/system/health/incidents`);
  if (has('messaging')) u.push(`${P}/messaging/status`, `${P}/messaging/wallets${q({limit: 30})}`);
  return u;
}

/** Filters whose choices come from the data: the roles of « Utilisateurs & accès », the actions of the audit log. */
export const AUDIT_ACTIONS_KEPT = 40;
export function followUps(url: string, body: unknown): string[] {
  const b = body as {roles?: {code?: unknown}[]; actions?: unknown[]} | null;
  if (!b) return [];
  if (url === `${P}/identities/filters`) return (b.roles ?? []).map(r => r?.code).filter((c): c is string => typeof c === 'string')
    .map(role => `${P}/identities${q({role, limit: 25})}`);
  if (url === `${P}/audit-log${q({sort: 'newest', limit: 50})}`) return (b.actions ?? []).filter((a): a is string => typeof a === 'string')
    .slice(0, AUDIT_ACTIONS_KEPT).map(action => `${P}/audit-log${q({action, sort: 'newest', limit: 50})}`);
  return [];
}

/** Once the platform member is known online: every screen above, one after the other, again every 15 minutes. */
export function usePlatformCopies(token: string, menu: string[] | null, online: boolean) {
  const keys = (menu ?? []).join(',');
  useEffect(() => {
    if (!online || !keys) return;
    const run = {active: true, busy: false};
    async function refresh() {
      if (run.busy || !run.active || navigator.onLine === false) return;
      run.busy = true;
      try {
        const queue = platformScreens(keys.split(','));
        for (let i = 0; i < queue.length; i++) {
          const url = queue[i];
          if (!run.active || !navigator.onLine) return;
          const r = await fetch(url, {headers: {Authorization: 'Bearer ' + token}}).catch(() => null);
          if (!r || r.headers.has('X-EduSync-Cached-At')) return;          // the server is silent: next round
          const more = r.ok ? followUps(url, await r.json().catch(() => null)) : [];
          if (!r.bodyUsed) void r.body?.cancel().catch(() => undefined);
          queue.push(...more.filter(u => !queue.includes(u)));
          await new Promise(res => setTimeout(res, 80));
        }
      } finally { run.busy = false; }
    }
    const first = setTimeout(() => void refresh(), 4000), again = setInterval(() => void refresh(), 15 * 60_000);
    return () => { run.active = false; clearTimeout(first); clearInterval(again); };
  }, [token, keys, online]);
}

/* A search made without network on the platform (robot de tous les rôles, 01/01/2027: « recherche » on schools, organisations,
   users and team said « pas disponible »): the device looks in the list it keeps for the same filters — only when that list
   is complete — in the fields a person searches by (name, code, e-mail). Never a guess: an incomplete list is no answer. */
const SEARCHED = ['name', 'label', 'code', 'full_name', 'email', 'school_name', 'display_name', 'phone'];
export function searchKept(body: unknown, term: string, paged = true): unknown | null {
  const b = body as {items?: unknown[]; total?: number; next_cursor?: unknown; has_more?: boolean} | null;
  if (!b || !Array.isArray(b.items)) return null;
  // complete: the answer says so, or the list is not paged at all (no limit asked, no page marker: « Organisations »)
  const complete = typeof b.total === 'number' ? b.total <= b.items.length : b.has_more === false || b.next_cursor === null
    || (!paged && !('has_more' in b) && !('next_cursor' in b));
  if (!complete) return null;
  const t = term.trim().toLocaleLowerCase('fr');
  const items = b.items.filter(x => SEARCHED.some(k => { const v = (x as Record<string, unknown>)?.[k]; return typeof v === 'string' && v.toLocaleLowerCase('fr').includes(t); }));
  return {...b, items, ...(typeof b.total === 'number' ? {total: items.length} : {}), device_search: true};
}
