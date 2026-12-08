// Propriétaire, 2026-12-08 : audit hors ligne des 13 rôles — les écrans fixes manquants sont préparés selon les droits.
import {describe,expect,it} from 'vitest';
import {dailyScreens,journalSince} from '../src/offline/screen_copies';
import {cacheableSchoolPath,OFFLINE_POLICY} from '../src/platform/offline_session';
const Y='11111111-1111-4111-8111-111111111111',now=new Date(2026,11,8,15,42);

describe('audit hors ligne de tous les rôles',()=>{
  it('Paramètres et Surveillance sont préparés pour chaque rôle',()=>{
    const u=dailyScreens(['students.read'],Y,now);
    expect(u).toContain('/api/v1/settings/overview');expect(u).toContain('/api/v1/supervision/incidents?state=active&domain=');
    expect(cacheableSchoolPath('/api/v1/supervision/incidents')).toBe(true);
  });
  it('rien de financier ni de messagerie pour un rôle sans ces droits',()=>{
    const u=dailyScreens(['students.read'],Y,now);
    expect(u.some(x=>x.includes('/finance/')||x.includes('/communications/')||x.includes('/settings/tariffs'))).toBe(false);
    expect(dailyScreens(['communications.read'],Y,now)).toContain('/api/v1/communications/templates');
  });
  it('« Accès & rôles » ne reste jamais sur l’appareil (identités)',()=>{
    expect(dailyScreens(['access.members.read','access.roles.read'],Y,now).some(x=>x.includes('/access/'))).toBe(false);
    for(const p of ['/api/v1/access/members','/api/v1/access/roles','/api/v1/access/journal'])expect(cacheableSchoolPath(p)).toBe(false);
  });
  it('le Journal de l’établissement a la même adresse toute la journée',()=>{
    expect(journalSince(30,new Date(2026,11,8,8,1))).toBe(journalSince(30,new Date(2026,11,8,17,59)));
    expect(dailyScreens(['audit.school.read'],Y,now)).toContain(`/api/v1/audit/events?limit=50&date_from=${encodeURIComponent(journalSince(30,now))}`);
  });
  it('assez de place pour toutes les copies d’un gestionnaire (mesuré : 466)',()=>{
    expect(OFFLINE_POLICY.SCHOOL.maxReads).toBeGreaterThanOrEqual(1000);
  });
});
