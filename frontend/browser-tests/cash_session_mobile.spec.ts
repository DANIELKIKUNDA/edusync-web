// @ts-check
import {expect,test} from '@playwright/test';

const school = {id:'school-test',code:'REC',name:'École de recette'};
const user = {id:'member-test',full_name:'Compte de recette',email:'caisse@example.test'};
const sessionId = '11111111-1111-4111-8111-111111111111';
const amount = {opening:'25000',receipts:'15000',expenses:'0',reversals:'0',expected_cash:'40000',counted:'40000',variance:'0'};
const session = {id:sessionId,membership_id:user.id,cashier_name:'Caissier de recette',business_date:'2026-12-02',
  opened_at:'2026-12-02T08:00:00+02:00',closed_at:'2026-12-02T15:00:00+02:00',status:'CLOSED',cdf:amount,usd:amount};
const operation = {created_at:'2026-12-02T13:00:00+02:00',kind:'RECEIPT',reference:'REC-TEST',currency:'CDF',
  amount:'15000',party:'Élève de recette',class_label:'6e primaire',allocation_detail:'Minerval · 15 000 FC'};

test.use({hasTouch:true});

for (const [role, extras] of [
  ['caissier', ['finance.cash.open','finance.cash.expense.create']],
  ['gestionnaire', ['finance.cash.other.read','finance.cash.journal.export']],
  ['promoteur', ['finance.cash.other.read']],
  ['chargé financier', ['finance.cash.other.read','finance.cash.day.close']],
  ['rôle personnalisé', ['finance.cash.open','finance.cash.expense.create']],
] as const) {
  test(`${role} : ouvre une session puis le détail du mouvement à 360 px`, async ({page}) => {
    await page.setViewportSize({width:360,height:780});
    const permissions=['finance.cash.read', ...extras];
    await page.route('**/api/**', route=>{
      const path = new URL(route.request().url()).pathname.replace('/api/v1','');
      if (path.endsWith('/stream')) return route.fulfill({contentType:'text/event-stream',body:''});
      let json:unknown={items:[],total:0};
      if(path==='/auth/refresh') json={access_token:'jeton-de-recette',scope:'SCHOOL',school,user,permissions};
      if(path==='/auth/contexts') json={contexts:[],current:{scope:'SCHOOL'},current_valid:true};
      if(path==='/access/me') json={membership_id:user.id,school_id:school.id,role_label:role,permissions,scoped:[],roles:[],
        navigation:[{key:'home',label:'Accueil',icon:'home'},{key:'finance',label:'Centre financier',icon:'wallet'}],widgets:[],actions:[]};
      if(path==='/finance/cash/sessions') json={items:[session],total:1,start:'2026-12-01',end:'2026-12-03',limit:20,offset:0};
      if(path==='/finance/cash/current') json={session:null};
      if(path===`/finance/cash/${sessionId}/journal`) json={session,items:[operation]};
      if(path==='/finance/cash/day-summary') json={sessions:[],open_count:0,closed_count:0,currencies:{CDF:amount,USD:amount}};
      if(path==='/finance/cash/day') json={day:'2026-12-03',status:'OPEN',closed:false,sessions:0,open_sessions:0,details:[],totals:[],operations:[{...operation,direction:'ENTREE',source:'PAIEMENT_ELEVE',user_name:'Caissier de recette'}],closure_snapshots:[]};
      return route.fulfill({json});
    });
    await page.goto('/');
    await page.getByRole('button',{name:'Ouvrir le menu',exact:true}).or(page.getByRole('button',{name:'Tous les modules',exact:true})).first().click();
    await page.getByRole('dialog',{name:'Menu EduSync'}).getByRole('button',{name:'Centre financier',exact:true}).click();
    await page.locator('button.cd-sess').first().tap();
    const dialog=page.getByRole('dialog',{name:/Caisse du/});
    const summary=dialog.getByRole('table',{name:'Synthèse'});
    await expect(summary).toBeVisible();
    const detail=dialog.getByText('Détail du mouvement',{exact:true});
    await detail.click();
    await expect(dialog.getByText('6e primaire',{exact:true})).toBeVisible();
    await expect(dialog.getByText('Minerval · 15 000 FC',{exact:true})).toBeVisible();
    expect(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
    expect(await summary.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
    await dialog.getByRole('button',{name:'Fermer',exact:true}).last().click();
    await expect(dialog).toHaveCount(0);
    if (permissions.includes('finance.cash.other.read')) {
      await page.getByText(/Opérations de la journée/).click();
      const dayDetail = page.locator('.dayOps .cashMovementDetails');
      await dayDetail.getByText('Détail du mouvement',{exact:true}).tap();
      await expect(dayDetail.getByText('6e primaire',{exact:true})).toBeVisible();
      await expect(dayDetail.getByText('Caissier de recette',{exact:true})).toBeVisible();
      expect(await dayDetail.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true);
    }
  });
}
