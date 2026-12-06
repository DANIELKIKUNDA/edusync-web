// @vitest-environment jsdom
// Owner, 2026-12-06: « les boutons Excel et PDF ne fonctionnent pas, même si je clique rien ne se fait ». The pressed
// button now says « Préparation… » at once (the others wait), and a failure is shown at the top instead of being swallowed.
import React from 'react';
import {afterEach,expect,it,vi} from 'vitest';
import {cleanup,render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
let release:(v:unknown)=>void=()=>{},fail:(e:unknown)=>void=()=>{};
vi.mock('../src/api',()=>({
  listYearSelector:vi.fn(async()=>[{id:'y',label:'2026-2027',is_current:true}]),
  recoveryMonthly:vi.fn(async()=>({academic_year:{id:'y',label:'2026-2027'},items:[],total:{month_label:'Total',debtors:null}})),
  recoveryClasses:vi.fn(async()=>({items:[]})),recoverySections:vi.fn(async()=>({items:[]})),recoveryFees:vi.fn(async()=>({items:[]})),
  recoveryMonthlyExport:vi.fn(()=>new Promise((res,rej)=>{release=res;fail=rej})),
}));
vi.mock('../src/platform/recovery_chart',()=>({RecoveryChart:()=>null}));
vi.mock('../src/platform/live',()=>({useLive:()=>0}));
vi.mock('../src/document_io',()=>({previewPdf:vi.fn(),exportManaged:vi.fn(async()=>'download')}));
import Recovery from '../src/recovery';
afterEach(cleanup);

it('le bouton dit « Préparation… », les autres attendent, puis une erreur s’affiche en haut',async()=>{
  const user=userEvent.setup();
  render(<Recovery token="t" can={()=>true}/>);
  const pdf=await screen.findByRole('button',{name:'Exporter en PDF'});
  await user.click(pdf);
  expect(pdf.textContent).toContain('Préparation…');
  expect(pdf.getAttribute('aria-busy')).toBe('true');
  expect((screen.getByRole('button',{name:'Exporter en Excel'}) as HTMLButtonElement).disabled).toBe(true);
  fail(new Error('Export du suivi impossible'));
  expect((await screen.findByRole('alert')).textContent).toContain('Export du suivi impossible');
  await waitFor(()=>expect(pdf.textContent).toBe('PDF'));
  expect((screen.getByRole('button',{name:'Exporter en Excel'}) as HTMLButtonElement).disabled).toBe(false);
});

it('réussi : le document part et le bouton redevient normal',async()=>{
  const {previewPdf}=await import('../src/document_io');
  const user=userEvent.setup();
  render(<Recovery token="t" can={()=>true}/>);
  const pdf=await screen.findByRole('button',{name:'Exporter en PDF'});
  await user.click(pdf);
  release(new Blob(['%PDF'],{type:'application/pdf'}));
  await waitFor(()=>expect(previewPdf).toHaveBeenCalledTimes(1));
  await waitFor(()=>expect(pdf.textContent).toBe('PDF'));
  expect(screen.queryByRole('alert')).toBeNull();
});
