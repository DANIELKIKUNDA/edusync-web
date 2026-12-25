import React from 'react';
import {createRoot} from 'react-dom/client';
import '@fontsource-variable/inter';
import './parents.css';
import {dismissBoot} from '../platform/boot';
import {whenPageLoaded} from '../platform/page_loaded';
import {takePaper} from './api';
import {ParentApp} from './app';

if ('serviceWorker' in navigator) whenPageLoaded(() => {
  navigator.serviceWorker.register('/sw.js?parents', {scope: '/parents'}).catch(() => {/* the portal stays usable online */});
});

class Net extends React.Component<{children: React.ReactNode}, {broken: boolean}> {
  state = {broken: false};
  static getDerivedStateFromError() { return {broken: true}; }
  componentDidCatch(e: unknown) { console.error('[EduSync Parents]', e); dismissBoot(); }
  render() {
    return this.state.broken ? <main className="pp-gate"><div className="pp-box" role="alert"><h1>Un problème est survenu</h1>
      <p>Fermez puis ouvrez de nouveau. Si cela continue, parlez-en à l’école.</p>
      <button type="button" className="pp-btn" onClick={() => location.reload()}>Réessayer</button></div></main> : this.props.children;
  }
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><Net><ParentApp paper={takePaper()}/></Net></React.StrictMode>);
