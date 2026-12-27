import {strToU8, zipSync} from 'fflate';
import {PDFDocument, StandardFonts, rgb, type PDFFont} from 'pdf-lib';

type Row = {
  matricule?: string; last_name?: string; middle_name?: string; first_name?: string;
  gender?: string; academic_year_label?: string; section_label?: string; class_label?: string;
  birth_date?: string; birth_place?: string; family_name?: string; family_phone?: string;
  primary_responsible?: string; primary_responsible_phone?: string; status?: string; deceased?: boolean;
};

const HEADERS = ['N°','Matricule','Élève','Sexe','Année','Section','Classe','Date naissance',
  'Lieu naissance','Responsable / foyer','Téléphone','Statut'];
const WIDTHS = [28,60,101,33,54,67,66,58,69,106,67,60];
const STATUS: Record<string,string> = {ACTIVE:'Actif',ABANDON:'Abandon',DECEASED:'Décès',TRANSFERRED:'Transféré',SUSPENDED:'Suspendu',GRADUATED:'Diplômé'};
const TITLE = 'Annuaire des élèves';
const XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>';
const SPREADSHEET = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
const OFFICE_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const PKG_REL = 'http://schemas.openxmlformats.org/package/2006/relationships';
const XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';

function tableRows(rows: Row[]): string[][] {
  return rows.map((row,i)=>[
    String(i+1),row.matricule||'', [row.last_name,row.middle_name,row.first_name].filter(Boolean).join(' '),
    row.gender||'',row.academic_year_label||'',row.section_label||'',row.class_label||'',
    row.birth_date?.split('-').reverse().join('/')||'',row.birth_place||'',
    row.primary_responsible||row.family_name||'',row.family_phone||row.primary_responsible_phone||'',
    STATUS[row.deceased?'DECEASED':row.status||'']||row.status||'',
  ]);
}

function escapeXml(value: string) {
  return value.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g,'')
    .replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
}

// A, B, … Z, AA, AB… — a class register has more than 26 columns.
const columnName=(j:number):string=>j<26?String.fromCharCode(65+j):columnName(Math.floor(j/26)-1)+String.fromCharCode(65+j%26);

function workbook(school: string, title: string, headers: string[], widths: number[], rows: string[][], notes: string[] = []) {
  const sheetRows = [[school],[title],...notes.map(note=>[note]),headers,...rows].map((row,i)=>
    `<row r="${i+1}">${row.map((cell,j)=>
      `<c r="${columnName(j)}${i+1}" t="inlineStr"><is><t xml:space="preserve">${escapeXml(String(cell??''))}</t></is></c>`).join('')}</row>`).join('');
  const columns=widths.map((width,i)=>`<col min="${i+1}" max="${i+1}" width="${Math.max(6,Math.round(width/4))}" customWidth="1"/>`).join('');
  const files = {
    '[Content_Types].xml': '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>',
    '_rels/.rels': `<Relationships xmlns="${PKG_REL}"><Relationship Id="rId1" Type="${OFFICE_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>`,
    'xl/workbook.xml': `<workbook xmlns="${SPREADSHEET}" xmlns:r="${OFFICE_REL}"><sheets><sheet name="Registre" sheetId="1" r:id="rId1"/></sheets></workbook>`,
    'xl/_rels/workbook.xml.rels': `<Relationships xmlns="${PKG_REL}"><Relationship Id="rId1" Type="${OFFICE_REL}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>`,
    'xl/worksheets/sheet1.xml': `<worksheet xmlns="${SPREADSHEET}"><cols>${columns}</cols><sheetData>${sheetRows}</sheetData></worksheet>`,
  };
  return zipSync(Object.fromEntries(Object.entries(files).map(([path,body])=>[path,strToU8(XML+body)])));
}

function wrap(value: string, font: PDFFont, width: number, size: number) {
  const chars=new Set(font.getCharacterSet());
  const text=[...value.normalize('NFC')].map(char=>chars.has(char.codePointAt(0)!) ? char : /\s/u.test(char) ? ' ' : '?').join('');
  const lines: string[]=[];
  let line='';
  for (const word of text.split(/\s+/)) {
    const candidate=line ? line+' '+word : word;
    if(font.widthOfTextAtSize(candidate,size)<=width){line=candidate;continue;}
    if(line)lines.push(line);
    line='';
    for(const char of word){
      if(line && font.widthOfTextAtSize(line+char,size)>width){lines.push(line);line='';}
      line+=char;
    }
  }
  lines.push(line);
  return lines;
}

/** The letterhead printed by the server PDFs (owner, 2026-12-08): name, address, phone and e-mail, motto. */
export type PrintedSchool = {name?:string|null;address?:string|null;city?:string|null;province?:string|null;phone?:string|null;email?:string|null;motto?:string|null};
export type SchoolInput = string | PrintedSchool;

export function schoolContactLines(school: PrintedSchool): string[] {
  const lines: string[] = [];
  const address=[school.address,school.city,school.province].filter(Boolean).join(' - ');
  if(address)lines.push(address);
  const contacts=[school.phone?`Tél. : ${school.phone}`:'',school.email?`E-mail : ${school.email}`:''].filter(Boolean).join(' | ');
  if(contacts)lines.push(contacts);
  return lines;
}

function asSchool(school: SchoolInput): PrintedSchool {
  return typeof school==='string' ? {name:school} : school;
}

export function printedAt(now=new Date()): string {
  const p=(n:number)=>String(n).padStart(2,'0');
  return `${p(now.getDate())}/${p(now.getMonth()+1)}/${now.getFullYear()} à ${p(now.getHours())}:${p(now.getMinutes())}`;
}

/** Column widths stretched to the usable width of the landscape A4 page (no narrow table in the middle of the sheet). */
export function fullWidths(widths: number[], usable=PAGE[0]-2*MARGIN): number[] {
  const total=widths.reduce((a,b)=>a+b,0)||1;
  return widths.map(w=>w*usable/total);
}

const PAGE: [number,number] = [841.89,595.28];   // A4 landscape, in points
const MARGIN = 24;

async function pdf(schoolInput: SchoolInput, title: string, columns: string[], rawWidths: number[], rows: string[][], notes: string[] = []) {
  const school=asSchool(schoolInput);
  const name=school.name||'École';
  const widths=fullWidths(rawWidths);
  const pdf=await PDFDocument.create();
  pdf.setTitle(title);
  const font=await pdf.embedFont(StandardFonts.Helvetica);
  const bold=await pdf.embedFont(StandardFonts.HelveticaBold);
  const italic=await pdf.embedFont(StandardFonts.HelveticaOblique);
  const blue=rgb(0.09,0.2,0.33), ink=rgb(0.06,0.09,0.16), muted=rgb(0.2,0.25,0.33);
  const [W,H]=PAGE;
  const centre=(page:ReturnType<typeof pdf.addPage>,text:string,y:number,f:PDFFont,size:number,color=muted)=>
    page.drawText(text,{x:(W-f.widthOfTextAtSize(text,size))/2,y,font:f,size,color});
  const addPage=()=>{
    const page=pdf.addPage(PAGE);
    let top=H-30;
    if(pdf.getPageCount()===1){
      // Same block as the server letterhead: name, contacts, motto, a line, then the centred title.
      centre(page,wrap(name,bold,W-2*MARGIN,13)[0],top,bold,13,ink); top-=13;
      for(const line of schoolContactLines(school)){centre(page,wrap(line,font,W-2*MARGIN,8.5)[0],top,font,8.5);top-=11;}
      if(school.motto){centre(page,wrap(school.motto,italic,W-2*MARGIN,8.5)[0],top,italic,8.5);top-=11;}
      page.drawLine({start:{x:MARGIN,y:top+4},end:{x:W-MARGIN,y:top+4},thickness:0.8,color:ink});
      top-=16;
      centre(page,title,top,bold,13,ink); top-=16;
      // What the table counts (« Frais : Minerval · Période : Octobre »), then year and currency — as on the server PDF.
      notes.forEach((note,i)=>{centre(page,wrap(note,i===0&&notes.length>1?bold:font,W-2*MARGIN,9)[0],top,i===0&&notes.length>1?bold:font,9,i===0&&notes.length>1?blue:muted);top-=12;});
      if(notes.length)top-=4;
    } else {
      centre(page,`${title} (suite)`,top,bold,11,ink); top-=18;
    }
    return {page,top};
  };
  let {page,top}=addPage(); let y=top;
  function draw(cells:string[][], header=false){
    const height=Math.max(...cells.map(cell=>cell.length))*10+7;
    let x=MARGIN;
    for(let i=0;i<cells.length;i++){
      page.drawRectangle({x,y:y-height,width:widths[i],height,borderWidth:0.35,borderColor:rgb(0.6,0.64,0.7),color:header?rgb(0.89,0.94,0.98):undefined});
      cells[i].forEach((line,j)=>page.drawText(line,{x:x+3,y:y-10-j*10,font:header?bold:font,size:header?7.5:8,color:blue}));
      x+=widths[i];
    }
    y-=height;
  }
  const headers=columns.map((header,i)=>wrap(header,bold,widths[i]-6,7.5));
  draw(headers,true);
  for(const row of rows){
    const cells=row.map((value,i)=>wrap(String(value??''),font,widths[i]-6,8));
    const lines=Math.max(...cells.map(cell=>cell.length));
    for(let offset=0;offset<lines;){
      if(y<49){({page,top}=addPage());y=top;draw(headers,true);}
      const available=Math.max(1,Math.floor((y-34-7)/10));
      draw(cells.map(cell=>cell.slice(offset,offset+available)));
      offset+=available;
    }
  }
  // Footer on every page, once the page count is known: school — title, « Imprimé le … », « Page i / n ».
  const stamp=`Imprimé le ${printedAt()}`, pages=pdf.getPages();
  pages.forEach((p,i)=>{
    p.drawLine({start:{x:MARGIN,y:21},end:{x:W-MARGIN,y:21},thickness:0.4,color:rgb(0.82,0.84,0.87)});
    p.drawText(wrap(`${name} — ${title}`,font,W/2-60,7)[0],{x:MARGIN,y:11,font,size:7,color:muted});
    p.drawText(stamp,{x:(W-font.widthOfTextAtSize(stamp,7))/2,y:11,font,size:7,color:muted});
    const label=`Page ${i+1} / ${pages.length}`;
    p.drawText(label,{x:W-MARGIN-font.widthOfTextAtSize(label,7),y:11,font,size:7,color:muted});
  });
  return pdf.save();
}

export async function studentDirectoryDocument(format:'pdf'|'xlsx',school:SchoolInput,students:Row[]) {
  const rows=tableRows(students);
  return tableDocument(format,school,TITLE,HEADERS,WIDTHS,rows);
}

export async function tableDocument(format:'pdf'|'xlsx',school:SchoolInput,title:string,headers:string[],widths:number[],rows:string[][],notes:string[]=[]) {
  const data=format==='pdf' ? await pdf(school,title,headers,widths,rows,notes) : workbook(asSchool(school).name||'École',title,headers,widths,rows,notes);
  // A real file name for the download button (« Annuaire des élèves » → annuaire_des_eleves.pdf), never a random code.
  const base=title.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,'_').replace(/^_+|_+$/g,'');
  return new File([Uint8Array.from(data)],`${base||'document'}.${format}`,{type:format==='pdf'?'application/pdf':XLSX});
}

export function enrollmentRegisterDocument(format:'pdf'|'xlsx',school:SchoolInput,rows:string[][]) {
  return tableDocument(format,school,'Registre des inscriptions',
    ['Matricule','Élève','Sexe','Classe','Section','Option','Type','Date d’inscription','Statut'],
    [77,148,38,100,78,90,88,82,78],rows);
}

export function familyDirectoryDocument(format:'pdf'|'xlsx',school:SchoolInput,rows:string[][]) {
  return tableDocument(format,school,'Répertoire des familles',
    ['Code famille','Famille / foyer','Responsable principal','Téléphone','Adresse','Enfants inscrits'],
    [93,145,153,100,185,98],rows);
}
