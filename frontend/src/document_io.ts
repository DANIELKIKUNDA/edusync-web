/* Point 5B — professional document I/O.
   PDF printing always previews first. Exports can use one school-selected folder and overwrite
   the same logical file instead of creating browser duplicates. */
export type ExportLocation={school:string;academicYear?:string;module:string;category:string;filename:string};
type DirHandle=any;
let rootHandle:DirHandle|null=null;
const clean=(s:string)=>s.replace(/[<>:"/\\|?*\x00-\x1F]/g,'_').replace(/\s+/g,' ').trim()||'Non classe';
export function supportsManagedExportFolder(){return typeof (window as any).showDirectoryPicker==='function'}
export async function chooseManagedExportFolder():Promise<boolean>{
 if(!supportsManagedExportFolder())return false;
 rootHandle=await (window as any).showDirectoryPicker({id:'edusync-documents',mode:'readwrite',startIn:'documents'});
 return !!rootHandle;
}
export function managedFolderReady(){return !!rootHandle}
async function child(root:DirHandle,name:string){return root.getDirectoryHandle(clean(name),{create:true})}
export async function exportManaged(blob:Blob,loc:ExportLocation):Promise<'managed'|'download'> {
 if(rootHandle){
   try{
    let d=await child(rootHandle,'Documents EduSync'); d=await child(d,loc.school); if(loc.academicYear)d=await child(d,loc.academicYear); d=await child(d,loc.module); d=await child(d,loc.category);
    const f=await d.getFileHandle(clean(loc.filename),{create:true}); const w=await f.createWritable(); await w.write(blob); await w.close(); return 'managed';
   }catch(e){console.warn('EduSync managed export unavailable, browser fallback',e)}
 }
 // The link is attached to the page before the click: a detached link is not always honoured by the browser (2026-10-25).
 const u=URL.createObjectURL(blob);const a=document.createElement('a');a.href=u;a.download=clean(loc.filename);a.rel='noopener';a.style.display='none';document.body.appendChild(a);a.click();setTimeout(()=>{a.remove();URL.revokeObjectURL(u)},30_000);return 'download';
}
/** The file name the server gave (Content-Disposition), or null. */
export function dispositionName(header:string|null):string|null{
  if(!header)return null;
  const star=/filename\*=UTF-8''([^;]+)/i.exec(header);
  if(star)try{return decodeURIComponent(star[1].trim())}catch{/* fall back to the plain name */}
  const plain=/filename="?([^";]+)"?/i.exec(header);
  return plain?plain[1].trim():null;
}
/** The body as a File carrying the server's file name (owner, 2026-12-09: « quand on télécharge le PDF son nom change »).
 *  A plain blob opened in the viewer has only a random address, which the browser used as the file name. */
export async function namedBlob(r:Response):Promise<Blob>{
  const blob=await r.blob();const name=dispositionName(r.headers.get('Content-Disposition'));
  return name&&typeof File==='function'?new File([blob],name,{type:blob.type}):blob;
}
/** « Synthèse par section » → « Synthese_par_section_2026-12-09.pdf » when the server gave no name. */
export function pdfFileName(blob:Blob,title='Document PDF',now=new Date()){
  const own=(blob as File).name;
  if(own)return own;
  const p=(n:number)=>String(n).padStart(2,'0');
  const base=title.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/[^A-Za-z0-9]+/g,'_').replace(/^_+|_+$/g,'')||'document';
  return `${base}_${now.getFullYear()}-${p(now.getMonth()+1)}-${p(now.getDate())}.pdf`;
}
/** PDF stays inside EduSync by default. The viewer still offers Print, Download and « Open separately ». */
export function previewPdf(blob:Blob,title='Document PDF'){
  const u=URL.createObjectURL(blob);
  const accepted=window.dispatchEvent(new CustomEvent('edusync:pdf-preview',{detail:{url:u,blob,title,filename:pdfFileName(blob,title),revokeOnClose:true}}));
  // dispatchEvent returning false only means preventDefault; the host is mounted in App for every authenticated space.
  if(!accepted)URL.revokeObjectURL(u);
}
export function previewPdfUrl(url:string,title='Document PDF'){
  window.dispatchEvent(new CustomEvent('edusync:pdf-preview',{detail:{url,title,revokeOnClose:false}}));
}
