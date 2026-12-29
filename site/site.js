const $=s=>document.querySelector(s),$$=s=>[...document.querySelectorAll(s)];
const WHATSAPP='https://wa.me/243977712959?text=',still=matchMedia('(prefers-reduced-motion:reduce)').matches;
const seen=(els,fn,o)=>{const w=new IntersectionObserver(es=>es.forEach(e=>fn(e,w)),o);els.forEach(e=>w.observe(e))};

/* 1. The ruled lines of a copybook, lifted like a page that turns. Drawn only while the opening is on screen. */
{
  const c=$('#lignes-cahier'),x=c.getContext('2d');let on=true,w,h,last=0,px=.5;
  const size=()=>{const r=Math.min(devicePixelRatio||1,1.5);w=c.clientWidth;h=c.clientHeight;c.width=w*r;c.height=h*r;x.setTransform(r,0,0,r,0,0)};
  const draw=t=>{
    x.clearRect(0,0,w,h);const n=w<700?22:38,step=w<700?26:20;
    for(let i=0;i<n;i++){
      const k=i/n;x.beginPath();
      for(let a=-step;a<=w+step;a+=step){const u=a/w,lift=Math.sin(u*3.1+t*.00028+k*2.1)*Math.sin(u*Math.PI*.9+.3)*(70+130*k)+Math.sin(u*7+t*.0005+k*5)*9*(1+(px-.5)*1.4);const y=h*.1+k*h*.72-lift;a<0?x.moveTo(a,y):x.lineTo(a,y)}
      x.strokeStyle=i%9===4?'rgba(255,203,46,.5)':`rgba(120,175,255,${.09+.24*Math.sin(k*Math.PI)})`;x.lineWidth=i%9===4?1.6:1;x.stroke();
    }};
  const loop=t=>{if(on&&t-last>30){last=t;draw(t)}if(!still)requestAnimationFrame(loop)};
  size();draw(0);addEventListener('resize',()=>{size();draw(last)});addEventListener('pointermove',e=>{px=e.clientX/innerWidth},{passive:true});
  seen([c],e=>{on=e.isIntersecting});if(!still)requestAnimationFrame(loop);
}
addEventListener('scroll',()=>$('.top').classList.toggle('solid',scrollY>40),{passive:true});$('.top').classList.toggle('solid',scrollY>40);

/* 2. The small blocks of a school day: they come one after the other, then start again. */
{
  const pops=$$('.pop');
  if(still)pops.forEach(p=>p.classList.add('on'));
  else{let i=0,on=true;seen([$('#pops')],e=>{on=e.isIntersecting},{rootMargin:'400px'});setTimeout(function next(){if(on){if(i<pops.length)pops[i].classList.add('on');else if(i===pops.length+3){pops.forEach(p=>p.classList.remove('on'));i=-1}i++}setTimeout(next,900)},1300)}
}

/* The opening leans a little towards the mouse. */
if(!still&&matchMedia('(hover:hover)').matches)$('.hero').addEventListener('pointermove',e=>{const s=$('.stage').style;s.setProperty('--mx',(e.clientX/innerWidth*2-1).toFixed(2));s.setProperty('--my',(e.clientY/innerHeight*2-1).toFixed(2))},{passive:true});

/* 3. What appears when one reaches it. */
seen($$('.rise'),(e,w)=>{
  if(!e.isIntersecting&&e.boundingClientRect.top>0)return;w.unobserve(e.target);e.target.classList.add('in');
  const n=e.target.querySelector('[data-count]'),marks=[...e.target.querySelectorAll('[data-mark]')];if(still)return;
  const run=(el,to)=>{const t0=performance.now(),f=t=>{const k=Math.min(1,(t-t0)/1100);el.textContent=Math.round(to*(1-(1-k)**3));if(k<1)requestAnimationFrame(f)};requestAnimationFrame(f)};
  if(n&&+n.dataset.count>2)run(n,+n.dataset.count);marks.forEach((m,i)=>{m.textContent='';setTimeout(()=>run(m,+m.dataset.mark),300+i*260)});
},{threshold:.12});

/* 4. The till that keeps working without Internet: an example on the page, nothing is sent anywhere. */
{
  const names=['Exaucée, 7e EB','Ruth, 2e primaire','Josué, 4e HP','Esther, 1re maternelle','David, 6e primaire'];
  const net=$('#reseau'),box=$('#caisse'),rows=$('#lignes'),say=$('#dire');let total=135000,n=0;
  const online=()=>net.getAttribute('aria-checked')==='true',mark=(em,sent)=>{em.className=sent?'sent':'wait';em.textContent=sent?'Envoyé':'Gardé ici'};
  net.addEventListener('click',()=>{
    const on=!online();net.setAttribute('aria-checked',on);net.lastElementChild.textContent=on?'Internet marche':'Internet est coupé';
    box.classList.toggle('off',!on);$('#etat').textContent=on?'En ligne':'Sans Internet';const kept=$$('#lignes .wait');
    if(on){kept.forEach(em=>mark(em,true));say.textContent=kept.length?`Internet est revenu : ${kept.length>1?`${kept.length} paiements sont partis`:'1 paiement est parti'}, une seule fois.`:'Chaque paiement part tout de suite vers l’école.'}
    else say.textContent='Le réseau est coupé. Encaissez quand même.';
  });
  $('#encaisser').addEventListener('click',()=>{
    const li=document.createElement('li'),who=document.createElement('span'),sum=document.createElement('b'),em=document.createElement('em');li.className='new';
    who.textContent=names[n++%names.length];sum.textContent='45 000 FC';mark(em,online());li.append(who,sum,em);rows.prepend(li);
    total+=45000;$('#total').textContent=`${total.toLocaleString('fr-FR').replace(/\s/g,' ')} FC`;
    say.textContent=online()?'Paiement envoyé à l’école.':'Paiement gardé sur l’appareil, avec son reçu. Remettez Internet pour l’envoyer.';
  });
}

/* 5. The call: everybody is there, one touches the absent ones. */
{
  const room=$('#places'),count=()=>{const a=room.querySelectorAll('[aria-pressed=true]').length;$('#compte').textContent=`${30-a} présents${a?`, ${a} absent${a>1?'s':''}`:''}`};
  for(let i=1;i<=30;i++){const b=document.createElement('button');b.type='button';b.textContent=i;b.setAttribute('aria-label',`Élève ${i}, absent`);b.setAttribute('aria-pressed',i===9||i===22);b.addEventListener('click',()=>{b.setAttribute('aria-pressed',b.getAttribute('aria-pressed')!=='true');count()});room.append(b)}count();
}

/* 6. The phone that changes with the person one is reading about. */
{
  const parts=$$('#visite article'),imgs=$$('#tenu img');
  const show=i=>{parts.forEach((p,k)=>p.classList.toggle('on',k===i));imgs.forEach((m,k)=>m.classList.toggle('on',k===i));$('#roles').dataset.hour=i};show(0);
  seen(parts,e=>{if(e.isIntersecting)show(+e.target.dataset.img)},{rootMargin:'-48% 0px -48% 0px'});
}

/* The money that waits outside: pupils × fees × share of late payers. Nothing leaves the page. */
{
  const fc=n=>`${n.toLocaleString('fr-FR').replace(/\s/g,'\u00a0')}\u00a0FC`,v=id=>+$(id).value;
  const show=()=>{const n=v('#eleves'),f=v('#frais'),late=Math.round(n*v('#retard')/10);
    $('#o-eleves').textContent=n.toLocaleString('fr-FR');$('#o-frais').textContent=fc(f);$('#o-retard').textContent=`${v('#retard')} sur 10`;
    $('#dehors').textContent=fc(late*f);$('#combien').textContent=late?`${late.toLocaleString('fr-FR')} élèves à suivre`:'Tout le monde a payé. Bravo !'};
  ['#eleves','#frais','#retard'].forEach(i=>$(i).addEventListener('input',show));show();
}

/* Everything EduSync does, one module at a time. */
{
  const tabs=$$('[role=tab]'),open=t=>tabs.forEach(b=>{const on=b===t;b.setAttribute('aria-selected',on);b.tabIndex=on?0:-1;$(`#${b.getAttribute('aria-controls')}`).hidden=!on});
  tabs.forEach((b,i)=>{b.addEventListener('click',()=>open(b));b.addEventListener('keydown',e=>{const d={ArrowRight:1,ArrowLeft:-1}[e.key];if(!d)return;const t=tabs[(i+d+tabs.length)%tabs.length];open(t);t.focus()})});
}

/* The visit in 40 seconds, read like a status: it goes on alone, one can stop it or turn the page. */
{
  const box=$('#film'),film=$('.film'),scenes=$$('#scenes>li'),bars=$$('.film-bars i'),pause=$('#pause');let at=0;
  const hold=on=>{film.classList.toggle('held-on',on);pause.textContent=on?'Continuer':'Pause'};
  const go=i=>{at=Math.max(0,Math.min(scenes.length-1,i));scenes.forEach((s,k)=>s.classList.toggle('on',k===at));
    bars.forEach((b,k)=>{b.className='';void b.offsetWidth;b.className=k<at||(k===at&&(still||at===scenes.length-1))?'past':k===at?'now':''});
    $('#avant').disabled=at===0;$('#apres').disabled=pause.disabled=at===scenes.length-1};
  $('.film-bars').addEventListener('animationend',()=>go(at+1));
  $('#avant').addEventListener('click',()=>{hold(false);go(at-1)});$('#apres').addEventListener('click',()=>{hold(false);go(at+1)});pause.addEventListener('click',()=>hold(!film.classList.contains('held-on')));if(still)pause.hidden=true;
  box.addEventListener('keydown',e=>{const d={ArrowRight:1,ArrowLeft:-1}[e.key];if(d){hold(false);go(at+d)}});
  $$('[data-dialog=film]').forEach(b=>b.addEventListener('click',()=>{scenes.forEach(s=>{const m=s.querySelector('img');if(m)m.loading='eager'});hold(false);go(0)}));
  $$('#menu nav a').forEach(a=>a.addEventListener('click',()=>$('#menu').close()));
}

/* 7. The price: the six formulas, made by touching the modules. */
const FORMULAS={F:['Finance',30],P:['Pédagogie',30],FR:['Finance et Portail parents',45],PR:['Pédagogie et Portail parents',45],FP:['Finance et Pédagogie',50],FPR:['Système complet',75]};
let formula='FPR';
{
  const mods=$$('[data-mod]'),price=$('#prix');
  const show=()=>{
    formula=mods.filter(m=>m.getAttribute('aria-pressed')==='true').map(m=>m.dataset.mod).join('');const f=FORMULAS[formula];
    $('#nom').textContent=f?f[0]:formula==='R'?'Portail parents':'Votre formule';price.textContent=f?`${f[1]} $`:'…';
    $('#aide').textContent=f?'Élèves, familles, personnel et documents sont compris.':formula==='R'?'Le Portail parents s’ajoute à Finance ou à Pédagogie. Choisissez l’un des deux.':'Touchez au moins Finance ou Pédagogie.';
    $('#choisir').disabled=!f;$('#choisir').hidden=!f;price.classList.remove('bump');void price.offsetWidth;price.classList.add('bump');
    $$('#formules tr').forEach(r=>r.classList.toggle('on',r.dataset.f===formula));
  };
  mods.forEach(m=>m.addEventListener('click',()=>{m.setAttribute('aria-pressed',m.getAttribute('aria-pressed')!=='true');show()}));show();
  $('#choisir').addEventListener('click',()=>{$('#demande').formule.value=formula;$('#creer').showModal()});
}

/* 8. The doors. The person sends the request themselves, from their own WhatsApp. */
$$('[data-dialog]').forEach(b=>b.addEventListener('click',()=>{$$('dialog[open]').forEach(d=>d.close());$(`#${b.dataset.dialog}`).showModal()}));
$$('dialog').forEach(d=>{d.addEventListener('click',e=>{if(e.target===d)d.close()});d.querySelector('[data-close]').addEventListener('click',()=>d.close())});
$('#demande').addEventListener('submit',e=>{
  e.preventDefault();const f=e.target,v=k=>f[k].value.trim();if(!v('ecole')||!v('ville'))return;const plan=FORMULAS[v('formule')];
  window.open(WHATSAPP+encodeURIComponent(`Bonjour, je veux créer mon école sur EduSync.\nÉcole : ${v('ecole')}\nVille : ${v('ville')}\nFormule : ${plan?`${plan[0]}, ${plan[1]} $ par mois`:'je ne sais pas encore'}`),'_blank','noopener');$('#creer').close();
});
