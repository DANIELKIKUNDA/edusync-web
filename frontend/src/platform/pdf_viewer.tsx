import React,{useEffect,useRef,useState} from 'react';
import {NavGlyph} from './nav_icons';
import pdfWorker from 'pdfjs-dist/build/pdf.worker.min.mjs?url';

export type PdfPreviewDetail={url:string;blob?:Blob;title?:string;filename?:string;revokeOnClose?:boolean};

/** The browser loads this engine outside the parents' offline copy (/parents only): asked once by the page itself, it is kept. */
const keepForOffline=()=>{if(navigator.serviceWorker?.controller)void fetch(pdfWorker).catch(()=>undefined)};

export function MobilePdf({url,blob}:{url:string;blob?:Blob}){
  const host=useRef<HTMLDivElement>(null);const [state,setState]=useState('Préparation de l’aperçu…');
  useEffect(()=>{let cancelled=false,task:any;const node=host.current;if(!node)return;
    (async()=>{try{setState('Préparation de l’aperçu…');const pdfjs=await import('pdfjs-dist');const data=blob?await blob.arrayBuffer():undefined;if(cancelled)return;pdfjs.GlobalWorkerOptions.workerSrc=pdfWorker;keepForOffline();task=pdfjs.getDocument(data?{data}:{url});const pdf=await task.promise;if(cancelled)return;node.replaceChildren();
      for(let number=1;number<=pdf.numPages;number++){if(cancelled)return;const page=await pdf.getPage(number);const base=page.getViewport({scale:1});const cssWidth=Math.max(280,Math.min(node.clientWidth-16,1000));const scale=cssWidth/base.width;const density=Math.min(window.devicePixelRatio||1,2);const viewport=page.getViewport({scale:scale*density});const canvas=document.createElement('canvas');canvas.className='pdfv-page';canvas.width=Math.floor(viewport.width);canvas.height=Math.floor(viewport.height);canvas.style.width=`${Math.floor(viewport.width/density)}px`;canvas.style.height=`${Math.floor(viewport.height/density)}px`;canvas.setAttribute('aria-label',`Page ${number} sur ${pdf.numPages}`);node.appendChild(canvas);await page.render({canvas,canvasContext:canvas.getContext('2d')!,viewport}).promise;}
      if(!cancelled)setState('');}catch{if(!cancelled)setState('Aperçu indisponible sur ce téléphone. Utilisez « Ouvrir séparément » ou « Télécharger ».');}})();
    return()=>{cancelled=true;void task?.destroy().catch(()=>{});node.replaceChildren()};},[url,blob]);
  return <div className="pdfv-mobile">{state&&<p role="status">{state}</p>}<div ref={host} style={{width:'100%',display:'grid',justifyItems:'center',gap:10}}/></div>;
}

export function PdfPreviewHost(){
  const [doc,setDoc]=useState<PdfPreviewDetail|null>(null);
  const [mobile,setMobile]=useState(()=>window.matchMedia?.('(max-width: 800px)').matches??false);
  const frame=useRef<HTMLIFrameElement>(null);
  useEffect(()=>{
    const open=(e:Event)=>{const d=(e as CustomEvent<PdfPreviewDetail>).detail;if(d?.url)setDoc(d)};
    window.addEventListener('edusync:pdf-preview',open);
    return()=>window.removeEventListener('edusync:pdf-preview',open);
  },[]);
  useEffect(()=>{const media=window.matchMedia?.('(max-width: 800px)');if(!media)return;const update=()=>setMobile(media.matches);update();media.addEventListener?.('change',update);return()=>media.removeEventListener?.('change',update)},[]);
  useEffect(()=>{
    if(!doc)return;
    const key=(e:KeyboardEvent)=>{if(e.key==='Escape'){e.preventDefault();close()}};
    window.addEventListener('keydown',key);
    return()=>window.removeEventListener('keydown',key);
  },[doc]);
  function close(){
    setDoc(cur=>{if(cur?.revokeOnClose)try{URL.revokeObjectURL(cur.url)}catch{/* ignore */}return null});
  }
  function print(){
    if(mobile && doc){window.open(doc.url,'_blank','noopener');return}
    try{frame.current?.contentWindow?.focus();frame.current?.contentWindow?.print()}
    catch{if(doc){const w=window.open(doc.url,'_blank');if(w)try{w.opener=null}catch{/* cross origin */}}}
  }
  if(!doc)return null;
  return <div className="pdfv-backdrop" onMouseDown={e=>e.target===e.currentTarget&&close()}>
    <section className="pdfv-shell" role="dialog" aria-modal="true" aria-label={doc.title||'Aperçu PDF'}>
      <header className="pdfv-head"><button type="button" className="pdfv-icon" onClick={close} aria-label="Retour"><NavGlyph g="chevronLeft" size={19}/></button>
        <div><b>{doc.title||'Document PDF'}</b><small>Aperçu dans EduSync</small></div>
        <div className="pdfv-actions"><button type="button" onClick={print}><NavGlyph g="print" size={16}/>Imprimer</button>
          <a href={doc.url} download={doc.filename||true}><NavGlyph g="download" size={16}/>Télécharger</a>
          <a href={doc.url} target="_blank" rel="noopener"><NavGlyph g="external" size={16}/>Ouvrir séparément</a>
          <button type="button" className="pdfv-icon" onClick={close} aria-label="Fermer"><NavGlyph g="close" size={18}/></button></div>
      </header>
      {mobile?<MobilePdf url={doc.url} blob={doc.blob}/>:<iframe ref={frame} className="pdfv-frame" src={`${doc.url}#toolbar=0`} title={doc.title||'Document PDF'}/>}
    </section>
  </div>;
}
