import {strToU8, zipSync} from 'fflate';
import {PDFDocument, StandardFonts, rgb, type PDFFont} from 'pdf-lib';

type Row = {
  matricule?: string; last_name?: string; middle_name?: string; first_name?: string;
  gender?: string; academic_year_label?: string; section_label?: string; class_label?: string;
  birth_date?: string; birth_place?: string; family_name?: string; family_phone?: string;
  primary_responsible?: string; primary_responsible_phone?: string; status?: string;
};

const HEADERS = ['N°','Matricule','Élève','Sexe','Année','Section','Classe','Date naissance',
  'Lieu naissance','Responsable / foyer','Téléphone','Statut'];
const WIDTHS = [28,60,101,33,54,67,66,58,69,106,67,60];
const STATUS: Record<string,string> = {ACTIVE:'Actif',ABANDON:'Abandon',TRANSFERRED:'Transféré',SUSPENDED:'Suspendu',GRADUATED:'Diplômé'};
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
    STATUS[row.status||'']||row.status||'',
  ]);
}

function escapeXml(value: string) {
  return value.replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F]/g,'')
    .replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
}

function workbook(school: string, title: string, headers: string[], widths: number[], rows: string[][]) {
  const sheetRows = [[school],[title],headers,...rows].map((row,i)=>
    `<row r="${i+1}">${row.map((cell,j)=>
      `<c r="${String.fromCharCode(65+j)}${i+1}" t="inlineStr"><is><t xml:space="preserve">${escapeXml(String(cell??''))}</t></is></c>`).join('')}</row>`).join('');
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

async function pdf(school: string, title: string, columns: string[], widths: number[], rows: string[][]) {
  const pdf=await PDFDocument.create();
  const font=await pdf.embedFont(StandardFonts.Helvetica);
  const bold=await pdf.embedFont(StandardFonts.HelveticaBold);
  const blue=rgb(0.09,0.2,0.33);
  const addPage=()=>{
    const page=pdf.addPage([842,595]);
    page.drawText(wrap(school,bold,780,14)[0],{x:24,y:567,font:bold,size:14,color:blue});
    page.drawText(title,{x:24,y:545,font:bold,size:12,color:blue});
    page.drawText(String(pdf.getPageCount()),{x:800,y:17,font,size:9,color:blue});
    return page;
  };
  let page=addPage(), y=520;
  function draw(cells:string[][], header=false){
    const height=Math.max(...cells.map(cell=>cell.length))*10+7;
    let x=24;
    for(let i=0;i<cells.length;i++){
      page.drawRectangle({x,y:y-height,width:widths[i],height,borderWidth:0.35,borderColor:rgb(0.73,0.79,0.83),color:header?rgb(0.89,0.94,0.98):undefined});
      cells[i].forEach((line,j)=>page.drawText(line,{x:x+3,y:y-10-j*10,font:header?bold:font,size:7,color:blue}));
      x+=widths[i];
    }
    y-=height;
  }
  const headers=columns.map((header,i)=>wrap(header,bold,widths[i]-6,7));
  draw(headers,true);
  for(const row of rows){
    const cells=row.map((value,i)=>wrap(String(value??''),font,widths[i]-6,7));
    const lines=Math.max(...cells.map(cell=>cell.length));
    for(let offset=0;offset<lines;){
      if(y<49){page=addPage();y=520;draw(headers,true);}
      const available=Math.max(1,Math.floor((y-34-7)/10));
      draw(cells.map(cell=>cell.slice(offset,offset+available)));
      offset+=available;
    }
  }
  return pdf.save();
}

export async function studentDirectoryDocument(format:'pdf'|'xlsx',school:string,students:Row[]) {
  const rows=tableRows(students);
  return tableDocument(format,school,TITLE,HEADERS,WIDTHS,rows);
}

async function tableDocument(format:'pdf'|'xlsx',school:string,title:string,headers:string[],widths:number[],rows:string[][]) {
  const data=format==='pdf' ? await pdf(school,title,headers,widths,rows) : workbook(school,title,headers,widths,rows);
  return new Blob([Uint8Array.from(data)],{type:format==='pdf'?'application/pdf':XLSX});
}

export function enrollmentRegisterDocument(format:'pdf'|'xlsx',school:string,rows:string[][]) {
  return tableDocument(format,school,'Registre des inscriptions',
    ['Matricule','Élève','Sexe','Classe','Section','Option','Type','Date d’inscription','Statut'],
    [77,148,38,100,78,90,88,82,78],rows);
}

export function familyDirectoryDocument(format:'pdf'|'xlsx',school:string,rows:string[][]) {
  return tableDocument(format,school,'Répertoire des familles',
    ['Code famille','Famille / foyer','Responsable principal','Téléphone','Adresse','Enfants inscrits'],
    [93,145,153,100,185,98],rows);
}
