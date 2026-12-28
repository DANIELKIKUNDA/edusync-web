const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const WHATSAPP='https://wa.me/243977712959?text=';

/* 1. The till that keeps working without Internet: an example on the page, nothing is sent anywhere. */
{
  const names=['Exaucé, 7e EB','Ruth, 2e primaire','Josué, 4e HP','Esther, 1re maternelle','David, 6e primaire'];
  const net=$('#reseau'),till=$('#caisse'),rows=$('#lignes'),say=$('#dire');let total=135000,n=0;
  const online=()=>net.getAttribute('aria-checked')==='true';
  const mark=(em,sent)=>{em.className=sent?'sent':'wait';em.textContent=sent?'Envoyé':'Gardé ici'};
  net.addEventListener('click',()=>{
    const on=!online();net.setAttribute('aria-checked',on);net.lastElementChild.textContent=on?'Internet marche':'Internet est coupé';
    till.classList.toggle('off',!on);$('#etat').textContent=on?'En ligne':'Sans Internet';
    const kept=$$('#lignes .wait');
    if(on){kept.forEach(em=>mark(em,true));say.textContent=kept.length?`Internet est revenu : ${kept.length>1?`${kept.length} paiements sont partis`:'1 paiement est parti'}, une seule fois.`:'Chaque paiement part tout de suite vers l’école.'}
    else say.textContent='Le réseau est coupé. Encaissez quand même.';
  });
  $('#encaisser').addEventListener('click',()=>{
    const li=document.createElement('li'),who=document.createElement('span'),sum=document.createElement('b'),em=document.createElement('em');
    who.textContent=names[n++%names.length];sum.textContent='45 000 FC';mark(em,online());li.append(who,sum,em);rows.prepend(li);
    while(rows.children.length>12)rows.lastElementChild.remove();
    total+=45000;$('#total').textContent=`${total.toLocaleString('fr-FR').replace(/\s/g,' ')} FC`;
    say.textContent=online()?'Paiement envoyé à l’école.':'Paiement gardé sur l’appareil, avec son reçu. Remettez Internet pour l’envoyer.';
  });
}

/* 2. One tab per person of the school. */
{
  const tabs=$$('[role=tab]');
  const show=i=>tabs.forEach((t,k)=>{const on=k===i;t.setAttribute('aria-selected',on);t.tabIndex=on?0:-1;$(`#p${k}`).hidden=!on});
  tabs.forEach((t,i)=>{
    t.addEventListener('click',()=>{show(i);t.scrollIntoView({block:'nearest',inline:'center'})});
    t.addEventListener('keydown',e=>{const step={ArrowRight:1,ArrowLeft:-1}[e.key];if(!step)return;const to=(i+step+tabs.length)%tabs.length;show(to);tabs[to].focus()});
  });
}

/* 3. Prices, with or without the parents' portal. */
const parents=$('#parents');
parents.addEventListener('click',()=>{
  const on=parents.getAttribute('aria-checked')!=='true';parents.setAttribute('aria-checked',on);
  $$('[data-a]').forEach(p=>p.textContent=`${on?p.dataset.b:p.dataset.a} $`);
});

/* 4. The request: the person sends it, from their own WhatsApp. */
const box=$('#creer'),form=$('#demande');
$$('[data-open]').forEach(b=>b.addEventListener('click',()=>{if(b.dataset.open)form.formule.value=b.dataset.open;box.showModal()}));
$('[data-close]').addEventListener('click',()=>box.close());
box.addEventListener('click',e=>{if(e.target===box)box.close()});
form.addEventListener('submit',e=>{
  e.preventDefault();const v=k=>form[k].value.trim();if(!v('ecole')||!v('ville'))return;
  const plan=parents.getAttribute('aria-checked')==='true'&&v('formule')!=='Je ne sais pas encore'?`${v('formule')}, avec le portail des parents`:v('formule');
  window.open(WHATSAPP+encodeURIComponent(`Bonjour, je veux créer mon école sur EduSync.\nÉcole : ${v('ecole')}\nVille : ${v('ville')}\nFormule : ${plan}`),'_blank','noopener');box.close();
});
