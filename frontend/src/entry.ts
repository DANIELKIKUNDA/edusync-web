// Three applications at one address (owner, 2026-12-25): the parents' portal under /parents, EduSync for the staff everywhere
// else. A parent never downloads the staff's application; the staff's one is unchanged (main.tsx).
import './platform/install_prompt';        // the browser's invitation to install may come before the application itself

if (/^\/parents(\/|$)/.test(location.pathname)) {
  document.title = 'EduSync Parents';
  document.querySelector('link[rel=manifest]')?.setAttribute('href', '/parents.webmanifest');   // installs as its own application
  void import('./parents/start');
} else if (/^\/creer-mon-ecole\/?$/.test(location.pathname)) {       // public: a school asks to open its space (owner, 2026-12-28)
  document.title = 'Créer mon école — EduSync';
  void import('./opening/start');
} else void import('./main');
