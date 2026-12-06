// Owner, 2026-12-06: « je vois la flèche retour au niveau école, mais au niveau plateforme je ne la vois pas ».
// The platform space gets the same « ‹ » as the school space: below its first screen the shell receives onBack, and every
// detail the platform opens (school, identity, audit…) is marked as pushed by the app, so « ‹ » walks the phone's stack.
import {readFileSync} from 'node:fs';
import {describe,expect,it} from 'vitest';
const src=(p:string)=>readFileSync(new URL(`../src/${p}`,import.meta.url),'utf8');

describe('flèche « ‹ » de l’espace plateforme',()=>{
  it('le Shell de la plateforme transmet onBack à la barre du haut, sauf sur son premier écran',()=>{
    const app=src('App.tsx');
    expect(app).toMatch(/<AppShell accountDock onBack=\{onBack\} orgLabel="Plateforme"/);
    expect(app).toMatch(/onBack=\{tab!==platformHome\?/);
  });
  it.each(['audit','campaigns','health','identities','messaging','schools','team'])('les fiches de « %s » sont marquées comme ouvertes par l’application',name=>{
    const file=src(`platform/${name}.tsx`);
    const pushes=file.match(/history\.pushState\([^;]*/g)||[];
    expect(pushes.length).toBeGreaterThan(0);
    for(const p of pushes)expect(p).toContain('edusyncPushed: true');
  });
});
