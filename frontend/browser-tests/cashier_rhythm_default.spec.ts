// Propriétaire, 08/12/2026 : avec un plan de famille (69 000 FC à chaque passage), le montant du PLAN est celui par défaut,
// même quand la caissière coche le mois elle-même ; « Seulement avril » reste à un clic. Données fictives.
import {test,expect} from '@playwright/test';

const school={id:'11111111-1111-4111-8111-111111111111',code:'REC',name:'École Recette'};
const user={id:'22222222-2222-4222-8222-222222222222',full_name:'Caissier Test',email:'cashier@example.test'};
const token=`e30.${btoa(JSON.stringify({sub:user.id,school_id:school.id}))}.sig`;
const pupil={student_id:'44444444-4444-4444-8444-444444444441',family_id:'33333333-3333-4333-8333-333333333333',matricule:'EDU-001',last_name:'TESTA',middle_name:'',first_name:'Amani',family_name:'Foyer Testa',enrollment_id:'55555555-5555-4555-8555-555555555551',class_label:'5e primaire',status:'VALIDATED'};
const permissions=['finance.checkout.collect','finance.checkout.search','finance.checkout.balance.read','finance.cash.read'];
const charges=[
  {id:'66666666-6666-4666-8666-666666666661',label:'Minerval',period_label:'Avril',currency:'CDF',net_amount:'55000',paid_amount:'29000',remaining:'26000',periodicity:'MONTHLY',eligible:true,requires:[]},
  {id:'66666666-6666-4666-8666-666666666662',label:'Minerval',period_label:'Mai',currency:'CDF',net_amount:'55000',paid_amount:'0',remaining:'55000',periodicity:'MONTHLY',eligible:false,requires:['66666666-6666-4666-8666-666666666661']}];

test('caisse : le plan de la famille est le montant par défaut, même si le mois est coché à la main',async({page})=>{
  await page.setViewportSize({width:1440,height:900});
  await page.route('**/api/**',async route=>{
    const path=new URL(route.request().url()).pathname.replace('/api/v1','');
    let body:unknown={items:[],total:0};
    if(path.endsWith('/stream'))return route.fulfill({contentType:'text/event-stream',body:''});
    if(path==='/auth/refresh')body={access_token:token,scope:'SCHOOL',school,user,permissions};
    else if(path==='/auth/contexts')body={contexts:[],current:{scope:'SCHOOL'},current_valid:true};
    else if(path==='/access/me')body={membership_id:'m',school_id:school.id,role_label:'Caissier',permissions,scoped:[],roles:[],navigation:[{key:'home',label:'Accueil',icon:'home'},{key:'finance',label:'Centre financier',icon:'wallet'}],widgets:[]};
    else if(path.startsWith('/finance/checkout/search'))body={items:[pupil]};
    else if(path.startsWith('/finance/checkout/balance/'))body={items:charges,rhythm:{id:'r1',amount:'69000',currency:'CDF',until_month:null,reason:'Rythme constaté'}};
    else if(path.startsWith('/finance/checkout/recommended'))body={ready:false,allocations:[],total:'0'};     // la proposition n'est pas prête
    else if(path.startsWith('/finance/checkout/registration-bundle/'))body={ready:true,items:[],totals:{}};
    else if(path.startsWith('/finance/checkout/fee-bundle/'))body={ready:false,items:[],totals:{}};
    else if(path==='/finance/checkout/payment-options')body={accepted_modes:['CASH'],partial_payments_enabled:true,partial_min_amount:'0',future_charge_payments_enabled:true,advance_payments_enabled:false};
    return route.fulfill({json:body});
  });
  await page.goto('/');
  await page.getByRole('complementary',{name:'Navigation principale'}).getByRole('button',{name:'Centre financier'}).click();
  await page.getByRole('textbox',{name:'Rechercher un élève ou une famille'}).fill('Amani');
  await page.getByRole('button',{name:/TESTA.*Amani/}).first().click();
  await page.getByRole('button',{name:/Avril.*Reste/}).click();                                     // cochée à la main
  const field=page.locator('#checkoutAmount');
  await expect(field).toHaveValue('69000');                                                         // le plan, pas 26 000
  await expect(page.getByText(/Mai/).last()).toBeVisible();
  const only=page.getByRole('button',{name:/Seulement avril : 26/});
  await expect(only).toBeVisible();
  await only.click();
  await expect(field).toHaveValue('26000');
  await page.getByRole('button',{name:/Revenir au plan : 69/}).click();
  await expect(field).toHaveValue('69000');
  await field.fill('');                                                                             // champ vidé : le plan compte quand même
  await expect(field).toHaveAttribute('placeholder','69000');
});
