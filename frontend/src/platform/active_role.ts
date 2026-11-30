// « Je travaille comme… » (propriétaire, 30/11/2026) : une personne qui a plusieurs rôles dans l'école (la caissière qui
// est aussi gestionnaire) choisit le rôle dans lequel elle travaille. Le choix est envoyé avec chaque requête vers le
// serveur (en-tête X-EduSync-Role) ; le serveur ne peut que RÉDUIRE les droits à ce rôle. Les opérations faites hors
// connexion et renvoyées plus tard (en-tête X-EduSync-Made-At) gardent les droits du moment où elles ont été faites.
const KEY = 'edusync.activeRole';
let membership: string | null = null;

type Saved = {membership: string; role: string};
function read(): Saved | null { try { const v = localStorage.getItem(KEY); return v ? JSON.parse(v) as Saved : null; } catch { return null; } }

/** The member now signed in (null after logout): a role chosen in another school or account never applies. */
export function setActiveMembership(id: string | null) { membership = id; }
export function activeRoleId(): string | null { const s = read(); return s && membership && s.membership === membership ? s.role : null; }
export function rememberActiveRole(role: string | null) {
  try { if (role && membership) localStorage.setItem(KEY, JSON.stringify({membership, role})); else localStorage.removeItem(KEY); } catch { /* optional */ }
}

let installed = false;
export function installActiveRoleHeader() {
  if (installed || typeof window === 'undefined' || typeof window.fetch !== 'function') return;
  installed = true;
  const base = window.fetch.bind(window);
  window.fetch = (input: RequestInfo | URL, init?: RequestInit) => {
    const role = activeRoleId();
    if (!role) return base(input, init);
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    if (!/\/api\//.test(url)) return base(input, init);
    const headers = new Headers(init?.headers ?? (input instanceof Request ? input.headers : undefined));
    if (!headers.has('Authorization') || headers.has('X-EduSync-Made-At') || headers.has('X-EduSync-Role')) return base(input, init);
    headers.set('X-EduSync-Role', role);
    return base(input, {...init, headers});
  };
}
