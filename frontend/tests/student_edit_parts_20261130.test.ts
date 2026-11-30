// Owner, 2026-11-30: correcting a pupil's first name failed (« Séparez la correction d'identité… ») because the form sent
// every field at once. Only what changed is sent, the identity apart from the rest of the profile.
import {describe,expect,it} from 'vitest';
import {studentEditParts} from '../src/schooling';

const pupil={last_name:'ALEXIA',middle_name:'LUHWEKA',first_name:'À COMPLÉTER',gender:'F',birth_date:null,birth_place:null,nationality:'congolaise',address:null,previous_school:'RIZIKI'};
const form=(x:Record<string,string>={})=>({last_name:'ALEXIA',middle_name:'LUHWEKA',first_name:'À COMPLÉTER',gender:'F',birth_date:'',birth_place:'',nationality:'congolaise',address:'',previous_school:'RIZIKI',...x});

describe('fiche élève : seuls les champs modifiés partent',()=>{
  it('le prénom seul → une demande d’identité, rien du profil',()=>{
    expect(studentEditParts(pupil,form({first_name:' Jean '}))).toEqual({identity:{first_name:'Jean'},profile:null});
  });
  it('prénom + lieu de naissance → deux demandes séparées',()=>{
    expect(studentEditParts(pupil,form({first_name:'Jean',birth_place:'Lubumbashi'}))).toEqual({identity:{first_name:'Jean'},profile:{birth_place:'Lubumbashi'}});
  });
  it('rien de changé → rien à envoyer',()=>{
    expect(studentEditParts(pupil,form())).toEqual({identity:null,profile:null});
  });
});
