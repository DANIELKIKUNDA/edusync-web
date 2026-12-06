from __future__ import annotations
from decimal import Decimal
from edusync.shared.infrastructure.xlsx_safety import neutralize_formulas
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Font,Alignment,PatternFill,Border,Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4,landscape
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.platypus import SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle

def _m(v): return f"{Decimal(str(v or 0)):,.0f}".replace(',',' ')
def monthly_xlsx(*,school,year_label,currency,rows,total):
    wb=Workbook();ws=wb.active;ws.title='Suivi mensuel';ws.merge_cells('A1:J1');ws['A1']=school.get('name','École');ws['A1'].font=Font(size=16,bold=True);ws['A1'].alignment=Alignment(horizontal='center')
    ws.merge_cells('A2:J2');ws['A2']='SUIVI MENSUEL DU RECOUVREMENT';ws['A2'].font=Font(size=13,bold=True);ws['A2'].alignment=Alignment(horizontal='center')
    ws.merge_cells('A3:J3');ws['A3']=f"Année scolaire : {year_label} · Devise : {currency}";ws['A3'].alignment=Alignment(horizontal='center')
    headers=['Mois','Redevables','En ordre','Non en ordre','Attendu','Encaissé caisse','Régularisé hors caisse','Régularisé total','Reste','Taux']
    for j,h in enumerate(headers,1):c=ws.cell(5,j,h);c.font=Font(bold=True,color='FFFFFF');c.fill=PatternFill('solid',fgColor='1F4E78');c.alignment=Alignment(horizontal='center',vertical='center',wrap_text=True)
    allrows=[*rows,total]
    for i,r in enumerate(allrows,6):
        vals=[r.get('month_label'),r.get('debtors'),r.get('in_order'),r.get('not_in_order'),r.get('expected'),r.get('cash_collected'),r.get('outside_cash'),r.get('regularized_total'),r.get('remaining'),float(r.get('recovery_rate') or 0)/100]
        for j,v in enumerate(vals,1):ws.cell(i,j,v)
        if r.get('month')=='TOTAL':
            for c in ws[i]:c.font=Font(bold=True);c.fill=PatternFill('solid',fgColor='D9EAF7')
        for j in range(5,10):ws.cell(i,j).number_format='#,##0.00'
        ws.cell(i,10).number_format='0.0%'
    widths=[16,13,12,14,17,18,22,20,17,12]
    for j,w in enumerate(widths,1):ws.column_dimensions[get_column_letter(j)].width=w
    ws.freeze_panes='A6';ws.auto_filter.ref=f'A5:J{5+len(allrows)}';ws.sheet_view.showGridLines=False;ws.print_title_rows='1:5';ws.page_setup.orientation='landscape';ws.page_setup.fitToWidth=1;ws.sheet_properties.pageSetUpPr.fitToPage=True
    neutralize_formulas(wb);out=BytesIO();wb.save(out);return out.getvalue()
def monthly_pdf(*,school,year_label,currency,rows,total):
    out=BytesIO();doc=SimpleDocTemplate(out,pagesize=landscape(A4),rightMargin=24,leftMargin=24,topMargin=24,bottomMargin=24);styles=getSampleStyleSheet();story=[Paragraph(school.get('name','École'),styles['Title']),Paragraph('SUIVI MENSUEL DU RECOUVREMENT',ParagraphStyle('sub',parent=styles['Heading2'],alignment=1)),Paragraph(f'Année scolaire : {year_label} · Devise : {currency}',ParagraphStyle('meta',parent=styles['Normal'],alignment=1)),Spacer(1,12)]
    data=[['Mois','Redev.','En ordre','Non ordre','Attendu','Caisse','Hors caisse','Régul. total','Reste','Taux']]
    for r in [*rows,total]:data.append([r.get('month_label'),'' if r.get('debtors') is None else r.get('debtors'),'' if r.get('in_order') is None else r.get('in_order'),'' if r.get('not_in_order') is None else r.get('not_in_order'),_m(r.get('expected')),_m(r.get('cash_collected')),_m(r.get('outside_cash')),_m(r.get('regularized_total')),_m(r.get('remaining')),f"{r.get('recovery_rate',0)} %"])
    t=Table(data,repeatRows=1,colWidths=[60,48,48,52,70,70,78,78,70,45]);t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#1F4E78')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTNAME',(0,-1),(-1,-1),'Helvetica-Bold'),('BACKGROUND',(0,-1),(-1,-1),colors.HexColor('#D9EAF7')),('GRID',(0,0),(-1,-1),.35,colors.HexColor('#CBD5E1')),('ALIGN',(1,1),(-1,-1),'RIGHT'),('VALIGN',(0,0),(-1,-1),'MIDDLE'),('FONTSIZE',(0,0),(-1,-1),7),('ROWBACKGROUNDS',(0,1),(-1,-2),[colors.white,colors.HexColor('#F8FAFC')])]))
    story+=[t,Spacer(1,8),Paragraph('Les effectifs mensuels ne sont pas additionnés dans le total général. Les montants et le taux global sont recalculés sur les obligations nettes de l’année sélectionnée.',styles['Normal'])];doc.build(story);return out.getvalue()

# ---------------------------------------------------------------- Registre financier de classe (propriétaire, 06/12/2026)
# Une école imprime ce registre pour renvoyer les élèves qui ne sont pas en ordre, et les agents le complètent parfois au stylo :
# A4 paysage pleine largeur, toutes les cases encadrées, lignes hautes, en-tête du tableau sur deux niveaux répété à chaque
# page, identité de l'école, pied calculé POUR CHAQUE MOIS ET CHAQUE FRAIS (register_footer, le même que l'écran).
FOOTER_LINES=(('debtors','Élèves redevables','count'),('expected','Montant attendu','money'),('regularized','Montant régularisé','money'),
              ('remaining','Reste à recouvrer','money'),('in_order','Élèves en ordre','count'),('not_in_order','Élèves non en ordre','count'),
              ('recovery_rate','Taux de recouvrement','rate'))
REGISTER_TITLE='REGISTRE FINANCIER DE CLASSE'

def _fr_date(v):
    """JJ/MM/AAAA (a date, or the ISO text the API gives)."""
    import datetime as _dt
    if isinstance(v,_dt.datetime):v=v.date()
    if isinstance(v,_dt.date):return v.strftime('%d/%m/%Y')
    try:return _dt.date.fromisoformat(str(v)[:10]).strftime('%d/%m/%Y')
    except ValueError:return ''

def _as_date(v):
    import datetime as _dt
    if isinstance(v,_dt.datetime):return v.date()
    if isinstance(v,_dt.date):return v
    try:return _dt.date.fromisoformat(str(v)[:10])
    except ValueError:return None

def _rate_fr(v):
    return '' if v is None else f"{Decimal(str(v)):.1f}".replace('.',',')+' %'

def _cell_amount(cell):
    """What the pupil paid for this column (cash + outside cash + advance), as shown in the register."""
    if not cell:return Decimal('0')
    return Decimal(str(cell.get('paid') or 0))+Decimal(str(cell.get('advance') or 0))

def _cell_text(cell):
    if cell and cell.get('status_label'):return cell['status_label']
    v=_cell_amount(cell);return _m(v) if v>0 else ''

def _footer_text(kind,v):
    if kind=='money':return _m(v)
    if kind=='rate':return _rate_fr(v)
    return '' if v is None else str(v)

def _column_groups(cols):
    """[(parent, first, last, two_levels)] — consecutive columns of the same fee become one parent header."""
    out=[];i=0
    while i<len(cols):
        j=i+1
        while j<len(cols) and cols[i]['parent'] and cols[j]['parent']==cols[i]['parent'] and cols[j]['group']==cols[i]['group']:j+=1
        parent=cols[i]['parent'] or ''
        two=j-i>1 or (parent and parent!=cols[i]['label'])
        out.append((parent if two else cols[i]['label'],i,j-1,bool(two)));i=j
    return out

def _contact_lines(school):
    lines=[]
    address=' - '.join(str(v) for v in (school.get('address'),school.get('city'),school.get('province')) if v)
    if address:lines.append(address)
    contacts=' | '.join(p for p in (f"Tél. : {school['phone']}" if school.get('phone') else '',f"E-mail : {school['email']}" if school.get('email') else '') if p)
    if contacts:lines.append(contacts)
    return lines

def _register_meta(data,year_label):
    parts=[f"Classe : {data.get('class_label') or ''}"]
    if data.get('section_label'):parts.append(f"Section : {data['section_label']}")
    parts+=[f"Année scolaire : {year_label}",f"Devise : {data.get('currency') or ''}"]
    return ' · '.join(parts)

def _signatory(school):
    from edusync.modules.documents.application.identity import signatory_line
    return signatory_line(school)

# ---------------------------------------------------------------- PDF
def _register_canvas(school_name,printed):
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.lib.units import mm
    class Pages(rl_canvas.Canvas):
        def __init__(self,*a,**k):super().__init__(*a,**k);self._pages=[];self._register_label='';self._register_first=0
        def showPage(self):self._pages.append(dict(self.__dict__));self._startPage()
        def save(self):
            n=len(self._pages)
            for i,state in enumerate(self._pages,1):self.__dict__.update(state);self._decor(i,n);super().showPage()
            super().save()
        def _decor(self,i,n):
            w,h=landscape(A4);self.setFont('Helvetica',7);self.setFillColor(colors.black)
            if self._register_label and self._pageNumber!=self._register_first:self.drawRightString(w-5*mm,h-5*mm,f"{self._register_label} (suite)")
            self.drawString(5*mm,3.5*mm,f"{school_name} — {REGISTER_TITLE.capitalize()}");self.drawCentredString(w/2,3.5*mm,f"Imprimé le {printed}");self.drawRightString(w-5*mm,3.5*mm,f"Page {i} / {n}")
    return Pages

def _label_mark(label):
    """Zero-size flowable: from here on, the top-right corner of each page names this class (pages after the first)."""
    from reportlab.platypus import Flowable
    class Mark(Flowable):
        width=height=0
        def draw(self):self.canv._register_label=label;self.canv._register_first=self.canv.getPageNumber()
    return Mark()

def _pdf_widths(cols,data,usable):
    """Column widths in points: N° 8 mm, pupil 45–60 mm (wraps), enrolment date 18 mm, each fee as wide as its widest figure,
    « Total » last. Returns chunks of column indexes: one chunk when everything fits at 7 pt, else « suite » pages."""
    from reportlab.lib.units import mm
    from reportlab.pdfbase.pdfmetrics import stringWidth
    f=data['footer'];by=f.get('by_column') or {};pad=5
    def need(texts,bold=False):return max([stringWidth(t,'Helvetica-Bold' if bold else 'Helvetica',7) for t in texts if t]+[0])+pad
    def head_need(label):return max([stringWidth(w,'Helvetica-Bold',6.5) for w in str(label).split()]+[0])+pad+1.5
    mins=[]
    for c in cols:
        texts=[_cell_text(st['cells'].get(c['key'])) for st in data['students']]
        foot=[_footer_text(kind,(by.get(c['key']) or {}).get(k)) for k,_,kind in FOOTER_LINES]
        mins.append(max(11*mm,need(texts),need(foot,True),head_need(c['label'])))
    by_student=f.get('by_student') or {}
    total=max(13*mm,need([_m(v) for v in by_student.values()]),need([_footer_text(kind,f.get(k)) for k,_,kind in FOOTER_LINES],True))
    fixed=8*mm+18*mm;name_min=45*mm
    chunks=[];cur=[];room=usable-fixed-name_min
    for i,wd in enumerate(mins):
        extra=total if i==len(mins)-1 else 0
        if cur and sum(mins[k] for k in cur)+wd+extra>room:chunks.append(cur);cur=[]
        cur.append(i)
    chunks.append(cur)
    if sum(mins[k] for k in chunks[-1])+total>room and len(chunks[-1])>1:chunks.append([chunks[-1].pop()])
    return mins,total,chunks

def _register_story(school,year_label,data,printed):
    from reportlab.lib.units import mm
    from reportlab.lib.enums import TA_CENTER,TA_LEFT
    from reportlab.platypus import Image,PageBreak,KeepTogether
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from edusync.modules.documents.application.object_store import logo_stream
    import html
    esc=lambda v:html.escape(str(v if v is not None else ''))
    page_w=landscape(A4)[0];usable=page_w-10*mm
    base=getSampleStyleSheet()['Normal']
    center=ParagraphStyle('rg-c',parent=base,alignment=TA_CENTER,fontSize=8,leading=10)
    ident=ParagraphStyle('rg-id',parent=center,fontSize=8.5,leading=11)
    title=ParagraphStyle('rg-t',parent=center,fontName='Helvetica-Bold',fontSize=13,leading=16)
    head=ParagraphStyle('rg-h',parent=center,fontName='Helvetica-Bold',fontSize=6.5,leading=7.8)
    name=ParagraphStyle('rg-n',parent=base,alignment=TA_LEFT,fontSize=7.5,leading=9)
    flabel=ParagraphStyle('rg-f',parent=base,fontName='Helvetica-Bold',fontSize=7.5,leading=9)
    cols=data['columns'];f=data['footer'];by=f.get('by_column') or {};by_student=f.get('by_student') or {}
    # Identity: logo on the left, the school in the middle — like the other school documents.
    lines=[f"<b><font size=12>{esc(school.get('name') or 'École')}</font></b>",*(esc(l) for l in _contact_lines(school))]
    if school.get('motto'):lines.append(f"<i>{esc(school['motto'])}</i>")
    identity=Paragraph('<br/>'.join(lines),ident)
    logo=logo_stream(school);brand=None
    if logo:
        try:brand=Table([[Image(logo,width=20*mm,height=20*mm),identity,'']],colWidths=[24*mm,usable-48*mm,24*mm])
        except Exception:brand=None
    if brand is None:brand=Table([[identity]],colWidths=[usable])
    brand.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'MIDDLE'),('LINEBELOW',(0,0),(-1,-1),0.8,colors.black),('BOTTOMPADDING',(0,0),(-1,-1),3),('LEFTPADDING',(0,0),(-1,-1),0)]))
    story=[_label_mark(f"{data.get('class_label') or ''} · {year_label}"),brand,Spacer(1,2.5*mm),Paragraph(REGISTER_TITLE,title),
           Paragraph(esc(_register_meta(data,year_label))+f" · Imprimé le {printed}",center),Spacer(1,3*mm)]
    mins,total_w,chunks=_pdf_widths(cols,data,usable)
    for n_chunk,chunk in enumerate(chunks):
        last=n_chunk==len(chunks)-1;sub=[cols[k] for k in chunk]
        widths=[mins[k] for k in chunk]+([total_w] if last else [])
        free=usable-8*mm-18*mm-sum(widths);name_w=min(60*mm,max(45*mm,free));spare=max(0,free-name_w)
        widths=[w+spare/len(widths) for w in widths]
        if n_chunk:
            story+=[PageBreak(),Paragraph(f"{REGISTER_TITLE} — {esc(data.get('class_label'))} (suite)",ParagraphStyle('rg-s',parent=title,fontSize=10,leading=13)),Spacer(1,2*mm)]
        # Two-level header: fee (or « Frais mensuels »), then month / instalment; single columns span both rows.
        h0=[Paragraph('N°',head),Paragraph('Élève',head),Paragraph("Date d'inscription",head)];h1=['','','']
        spans=[('SPAN',(0,0),(0,1)),('SPAN',(1,0),(1,1)),('SPAN',(2,0),(2,1))]
        for parent,a,b,two in _column_groups(sub):
            for k in range(a,b+1):
                h0.append(Paragraph(esc(parent),head) if k==a else '');h1.append(Paragraph(esc(sub[k]['label']),head) if two else '')
            if two and b>a:spans.append(('SPAN',(3+a,0),(3+b,0)))
            if not two:spans.append(('SPAN',(3+a,0),(3+a,1)))
        if last:h0.append(Paragraph('Total',head));h1.append('');spans.append(('SPAN',(len(h0)-1,0),(len(h0)-1,1)))
        rows=[h0,h1]
        for i,st in enumerate(data['students'],1):
            nm=st['student_name'] or '';fits=stringWidth(nm,'Helvetica',7.5)<=name_w-5
            row=[str(i),nm if fits else Paragraph(esc(nm),name),_fr_date(st.get('enrolled_on'))]+[_cell_text(st['cells'].get(c['key'])) for c in sub]
            if last:row.append(_m(by_student.get(str(st.get('student_id')),0)))
            rows.append(row)
        first_foot=len(rows)
        for k,label,kind in FOOTER_LINES:
            row=[Paragraph(label,flabel),'','']+[_footer_text(kind,(by.get(c['key']) or {}).get(k)) for c in sub]
            if last:row.append(_footer_text(kind,f.get(k)))
            rows.append(row)
        t=Table(rows,colWidths=[8*mm,name_w,18*mm]+widths,repeatRows=2,hAlign='CENTER')
        style=[('GRID',(0,0),(-1,-1),0.6,colors.black),('BOX',(0,0),(-1,-1),1,colors.black),('BACKGROUND',(0,0),(-1,1),colors.HexColor('#EDEDED')),
               ('FONTNAME',(0,0),(-1,-1),'Helvetica'),('FONTSIZE',(0,0),(-1,-1),7),('FONTSIZE',(1,2),(1,first_foot-1),7.5),('VALIGN',(0,0),(-1,-1),'MIDDLE'),
               ('ALIGN',(0,2),(0,-1),'CENTER'),('ALIGN',(2,2),(2,-1),'CENTER'),('ALIGN',(3,2),(-1,-1),'RIGHT'),
               ('LEFTPADDING',(0,0),(-1,-1),2.5),('RIGHTPADDING',(0,0),(-1,-1),2.5),('TOPPADDING',(0,0),(-1,1),3),('BOTTOMPADDING',(0,0),(-1,1),3),
               ('TOPPADDING',(0,2),(-1,first_foot-1),6.6),('BOTTOMPADDING',(0,2),(-1,first_foot-1),6.6),   # ≥ 7,5 mm per pupil: room for a pen
               ('BACKGROUND',(0,first_foot),(-1,-1),colors.HexColor('#F2F2F2')),('FONTNAME',(3,first_foot),(-1,-1),'Helvetica-Bold'),
               ('TOPPADDING',(0,first_foot),(-1,-1),4),('BOTTOMPADDING',(0,first_foot),(-1,-1),4),('LINEABOVE',(0,first_foot),(-1,first_foot),1.2,colors.black),
               ('NOSPLIT',(0,max(2,first_foot-1)),(-1,-1)),*spans]
        if last:style.append(('FONTNAME',(-1,2),(-1,-1),'Helvetica-Bold'))
        for r in range(first_foot,len(rows)):style.append(('SPAN',(0,r),(2,r)))
        for r,st in enumerate(data['students'],2):
            for j,c in enumerate(sub,3):
                cell=st['cells'].get(c['key'])
                if cell and cell.get('status_label'):style+=[('ALIGN',(j,r),(j,r),'CENTER'),('FONTNAME',(j,r),(j,r),'Helvetica-Oblique')]
        t.setStyle(TableStyle(style));story.append(t)
    # Year summary + signature, kept together at the end of the class.
    synth=Table([[Paragraph('Synthèse de l’année',flabel),'']]+[[label,_footer_text(kind,f.get(k))] for k,label,kind in FOOTER_LINES],colWidths=[45*mm,32*mm])
    synth.setStyle(TableStyle([('GRID',(0,0),(-1,-1),0.6,colors.black),('BOX',(0,0),(-1,-1),1,colors.black),('SPAN',(0,0),(1,0)),('BACKGROUND',(0,0),(-1,0),colors.HexColor('#EDEDED')),
                               ('FONTSIZE',(0,1),(-1,-1),8),('FONTNAME',(1,1),(1,-1),'Helvetica-Bold'),('ALIGN',(1,1),(1,-1),'RIGHT'),('VALIGN',(0,0),(-1,-1),'MIDDLE')]))
    signer=_signatory(school);place=school.get('city') or ''
    sign=Paragraph(('Fait à %s, le %s<br/><br/>' % (esc(place),printed[:10]) if place else f"Le {printed[:10]}<br/><br/>")+
                   "Signature et cachet :<br/><br/><br/><br/>_______________________________<br/>"+(f"<b>{esc(signer)}</b>" if signer else 'Nom et fonction'),ParagraphStyle('rg-sg',parent=base,fontSize=8.5,leading=11))
    story+=[Spacer(1,4*mm),KeepTogether([Table([[synth,'',sign]],colWidths=[80*mm,usable-160*mm,80*mm],style=[('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),0)])])]
    return story

def _register_pdf(school,year_label,registers):
    from reportlab.lib.units import mm
    from reportlab.platypus import PageBreak
    from edusync.shared.infrastructure.school_time import school_now
    printed=f"{school_now():%d/%m/%Y à %H:%M}"
    out=BytesIO();doc=SimpleDocTemplate(out,pagesize=landscape(A4),leftMargin=5*mm,rightMargin=5*mm,topMargin=8*mm,bottomMargin=8*mm,
                                         title=REGISTER_TITLE.capitalize(),author=school.get('name') or 'EduSync')
    story=[]
    for i,data in enumerate(registers):
        if i:story.append(PageBreak())           # each class starts on a new page, with the same header
        story+=_register_story(school,year_label,data,printed)
    doc.build(story,canvasmaker=_register_canvas(school.get('name') or 'École',printed));return out.getvalue()

def class_register_pdf(*,school,year_label,data):
    return _register_pdf(school,year_label,[data])

def class_register_bundle_pdf(*,school,year_label,registers):
    """One printable PDF, one complete class register after another (each on a new page, numbered « Page x / y »)."""
    return _register_pdf(school,year_label,list(registers))

# ---------------------------------------------------------------- Excel
# Locale-independent « 1 250 000 » (a French or an English Excel prints the same).
XLSX_MONEY='[>=1000000]#" "###" "##0;[>=1000]#" "##0;0'
XLSX_HEADER_ROWS=(6,7)

def _register_sheet(ws,*,school,year_label,data,printed):
    from openpyxl.worksheet.page import PageMargins
    from edusync.modules.documents.application.object_store import logo_stream
    cols=data['columns'];f=data['footer'];by=f.get('by_column') or {};by_student=f.get('by_student') or {}
    n=3+len(cols)+1;last=get_column_letter(n)
    thin=Side(style='thin',color='000000');box=Border(left=thin,right=thin,top=thin,bottom=thin)
    grey=PatternFill('solid',fgColor='EDEDED');light=PatternFill('solid',fgColor='F2F2F2')
    mid=Alignment(horizontal='center',vertical='center',wrap_text=True)
    # Identity (rows 1–3), title (4), class / year (5); the logo floats at A1 like the other school documents.
    contacts=' | '.join(_contact_lines(school))
    for row,text,font in [(1,school.get('name') or 'École',Font(size=14,bold=True)),(2,contacts,Font(size=9)),(3,school.get('motto') or '',Font(size=9,italic=True)),
                          (4,REGISTER_TITLE,Font(size=13,bold=True)),(5,f"{_register_meta(data,year_label)} · Imprimé le {printed}",Font(size=10))]:
        ws.merge_cells(start_row=row,start_column=1,end_row=row,end_column=n);c=ws.cell(row,1,text);c.font=font;c.alignment=Alignment(horizontal='center',vertical='center')
        ws.row_dimensions[row].height=20 if row in (1,4) else 15
    logo=logo_stream(school)
    if logo:
        from openpyxl.drawing.image import Image as XLImage
        try:img=XLImage(logo);img.width=img.height=62;ws.add_image(img,'A1')
        except Exception:pass
    h0,h1=XLSX_HEADER_ROWS
    for col,label in ((1,'N°'),(2,'Élève'),(3,"Date d'inscription"),(n,'Total')):
        ws.merge_cells(start_row=h0,start_column=col,end_row=h1,end_column=col);ws.cell(h0,col,label)
    for parent,a,b,two in _column_groups(cols):
        if two:
            if b>a:ws.merge_cells(start_row=h0,start_column=4+a,end_row=h0,end_column=4+b)
            ws.cell(h0,4+a,parent)
            for k in range(a,b+1):ws.cell(h1,4+k,cols[k]['label'])
        else:
            ws.merge_cells(start_row=h0,start_column=4+a,end_row=h1,end_column=4+a);ws.cell(h0,4+a,parent)
    for r in (h0,h1):
        for j in range(1,n+1):c=ws.cell(r,j);c.font=Font(bold=True,size=9);c.alignment=mid;c.fill=grey;c.border=box
    ws.row_dimensions[h0].height=18;ws.row_dimensions[h1].height=30
    # Pupils: real dates (JJ/MM/AAAA), real numbers, every box framed, tall rows for the pen.
    widths={1:4.5,2:30,3:11.5,**{4+k:8.5 for k in range(len(cols))},n:11}
    px=sum(w*7+5 for w in widths.values());scale=min(1.0,1085/px)       # A4 landscape printable width ≈ 1 085 px at 100 %
    pupil_h=round(max(22,21.5/scale),1)                                  # ≥ 7,5 mm once Excel fits the width
    r=h1
    for i,st in enumerate(data['students'],1):
        r+=1;lines=max(1,-(-len(st['student_name'] or '')//30));ws.row_dimensions[r].height=max(pupil_h,14.5*lines+4)   # long names wrap, never cut
        ws.cell(r,1,i).alignment=Alignment(horizontal='center',vertical='center')
        ws.cell(r,2,st['student_name']).alignment=Alignment(horizontal='left',vertical='center',wrap_text=True)
        d=ws.cell(r,3,_as_date(st.get('enrolled_on')));d.number_format='DD/MM/YYYY';d.alignment=Alignment(horizontal='center',vertical='center')
        for j,col in enumerate(cols,4):
            cell=st['cells'].get(col['key']);c=ws.cell(r,j)
            if cell and cell.get('status_label'):c.value=cell['status_label'];c.font=Font(italic=True,size=9);c.alignment=Alignment(horizontal='center',vertical='center')
            else:
                v=_cell_amount(cell)
                if v>0:c.value=float(v)
                c.number_format=XLSX_MONEY;c.alignment=Alignment(horizontal='right',vertical='center')
        t=ws.cell(r,n,float(by_student.get(str(st.get('student_id')),0)));t.number_format=XLSX_MONEY;t.font=Font(bold=True);t.alignment=Alignment(horizontal='right',vertical='center')
        for j in range(1,n+1):ws.cell(r,j).border=box
    for k,label,kind in FOOTER_LINES:
        r+=1;ws.row_dimensions[r].height=17
        ws.merge_cells(start_row=r,start_column=1,end_row=r,end_column=3);ws.cell(r,1,label)
        values=[(by.get(c['key']) or {}).get(k) for c in cols]+[f.get(k)]
        for j,v in enumerate(values,4):
            c=ws.cell(r,j)
            if v is not None:c.value=_rate_fr(v) if kind=='rate' else float(v) if kind=='money' else int(v)   # « 62,5 % » on every computer
            c.number_format={'money':XLSX_MONEY,'rate':'@','count':'0'}[kind];c.alignment=Alignment(horizontal='right',vertical='center')
        for j in range(1,n+1):c=ws.cell(r,j);c.border=box;c.fill=light;c.font=Font(bold=True,size=9)
        ws.cell(r,1).alignment=Alignment(horizontal='left',vertical='center')
    foot_end=r
    signer=_signatory(school)
    r+=2;ws.merge_cells(start_row=r,start_column=1,end_row=r,end_column=n);ws.row_dimensions[r].height=30
    ws.cell(r,1,f"Signature et cachet : ______________________   {signer}".rstrip()).alignment=Alignment(horizontal='right',vertical='bottom')
    for j,w in widths.items():ws.column_dimensions[get_column_letter(j)].width=w
    # Print exactly as on paper: A4 landscape, one page wide, as many pages tall as needed, header rows on every page.
    ws.page_setup.paperSize=ws.PAPERSIZE_A4;ws.page_setup.orientation='landscape'
    ws.sheet_properties.pageSetUpPr.fitToPage=True;ws.page_setup.fitToWidth=1;ws.page_setup.fitToHeight=0
    ws.page_margins=PageMargins(left=5/25.4,right=5/25.4,top=10/25.4,bottom=10/25.4,header=4/25.4,footer=4/25.4)
    ws.print_options.horizontalCentered=True
    ws.print_title_rows=f'{h0}:{h1}';ws.print_area=f'A1:{last}{r}'
    ws.oddFooter.left.text=f"{data.get('class_label') or ''} · {year_label}";ws.oddFooter.center.text=f"Imprimé le {printed}";ws.oddFooter.right.text='Page &P / &N'
    for part in (ws.oddFooter.left,ws.oddFooter.center,ws.oddFooter.right):part.size=8
    ws.freeze_panes=ws.cell(h1+1,4).coordinate;ws.sheet_view.showGridLines=False
    return foot_end

def _printed_now():
    from edusync.shared.infrastructure.school_time import school_now
    return f"{school_now():%d/%m/%Y à %H:%M}"

def class_register_xlsx(*,school,year_label,data):
    wb=Workbook();ws=wb.active;ws.title='Registre de classe'
    _register_sheet(ws,school=school,year_label=year_label,data=data,printed=_printed_now())
    neutralize_formulas(wb);out=BytesIO();wb.save(out);return out.getvalue()

def class_register_bundle_xlsx(*,school,year_label,registers):
    """One workbook, one clearly named worksheet per class, each with the full print layout."""
    wb=Workbook();wb.remove(wb.active);printed=_printed_now()
    for index,register in enumerate(registers,1):
        title=''.join(ch for ch in (register.get('class_label') or f'Classe {index}') if ch not in '[]:*?/\\')[:31] or f'Classe {index}'
        base=title;suffix=2
        while title in wb.sheetnames:title=f"{base[:27]} ({suffix})";suffix+=1
        _register_sheet(wb.create_sheet(title),school=school,year_label=year_label,data=register,printed=printed)
    neutralize_formulas(wb);out=BytesIO();wb.save(out);return out.getvalue()

def summary_xlsx(*,school,title,year_label,currency,rows,total,first='Libellé'):
    wb=Workbook();ws=wb.active;ws.title='Synthèse';headers=[first,'Redevables','En ordre','Non en ordre','Attendu','Encaissé caisse','Régul. hors caisse','Régul. total','Reste','Taux']
    ws.merge_cells('A1:J1');ws['A1']=school.get('name','École');ws['A1'].font=Font(size=16,bold=True);ws['A1'].alignment=Alignment(horizontal='center')
    ws.merge_cells('A2:J2');ws['A2']=title;ws['A2'].font=Font(size=13,bold=True);ws['A2'].alignment=Alignment(horizontal='center');ws.merge_cells('A3:J3');ws['A3']=f'Année scolaire : {year_label} · Devise : {currency}';ws['A3'].alignment=Alignment(horizontal='center')
    for j,h in enumerate(headers,1):ws.cell(5,j,h).font=Font(bold=True)
    for i,r in enumerate([*rows,total],6):
        vals=[r.get('label') or r.get('month_label'),r.get('debtors'),r.get('in_order'),r.get('not_in_order'),r.get('expected'),r.get('cash_collected'),r.get('outside_cash'),r.get('regularized_total'),r.get('remaining'),float(r.get('recovery_rate') or 0)/100]
        for j,v in enumerate(vals,1):ws.cell(i,j,v)
        ws.cell(i,10).number_format='0.0%'
        if i==5+len(rows)+1:
            for c in ws[i]:c.font=Font(bold=True);c.fill=PatternFill('solid',fgColor='D9EAF7')
    ws.freeze_panes='A6';ws.page_setup.orientation='landscape';ws.page_setup.fitToWidth=1
    neutralize_formulas(wb);out=BytesIO();wb.save(out);return out.getvalue()

def summary_pdf(*,school,title,year_label,currency,rows,total,first='Libellé'):
    out=BytesIO();doc=SimpleDocTemplate(out,pagesize=landscape(A4),leftMargin=20,rightMargin=20,topMargin=20,bottomMargin=20);styles=getSampleStyleSheet();story=[Paragraph(school.get('name','École'),styles['Title']),Paragraph(title,styles['Heading2']),Paragraph(f'Année scolaire : {year_label} · Devise : {currency}',styles['Normal']),Spacer(1,8)]
    data=[[first,'Redev.','En ordre','Non ordre','Attendu','Caisse','Hors caisse','Régul. total','Reste','Taux']]
    for r in [*rows,total]:data.append([r.get('label') or r.get('month_label'),r.get('debtors',''),r.get('in_order',''),r.get('not_in_order',''),_m(r.get('expected')),_m(r.get('cash_collected')),_m(r.get('outside_cash')),_m(r.get('regularized_total')),_m(r.get('remaining')),f"{r.get('recovery_rate',0)} %"])
    t=Table(data,repeatRows=1);t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#1F4E78')),('TEXTCOLOR',(0,0),(-1,0),colors.white),('FONTNAME',(0,0),(-1,0),'Helvetica-Bold'),('FONTNAME',(0,-1),(-1,-1),'Helvetica-Bold'),('BACKGROUND',(0,-1),(-1,-1),colors.HexColor('#D9EAF7')),('GRID',(0,0),(-1,-1),.3,colors.HexColor('#CBD5E1')),('FONTSIZE',(0,0),(-1,-1),6.5)]));story.append(t);doc.build(story);return out.getvalue()


# ---------------------------------------------------------------- 2026-10-25 — Suivi financier : liste à emporter en classe
def followup_pdf(*, school, year_label, data, only_not_in_order=True):
    """Printable list for the person who goes into the classroom: pupils not in order (or all), what they owe, which periods."""
    rows = [r for r in data["rows"] if r["status"] in ("PARTIAL", "NONE")] if only_not_in_order else [r for r in data["rows"] if r["status"] != "NA"]
    out = BytesIO(); doc = SimpleDocTemplate(out, pagesize=A4, rightMargin=24, leftMargin=24, topMargin=24, bottomMargin=24); st = getSampleStyleSheet()
    small = ParagraphStyle("s", parent=st["Normal"], fontSize=8, leading=10)
    title = "ÉLÈVES NON EN ORDRE" if only_not_in_order else "SITUATION DES ÉLÈVES"
    story = [Paragraph(school.get("name", "École"), st["Title"]), Paragraph(f"{title} — {data['class_label']}", st["Heading2"]),
             Paragraph(f"{data['title']} · Année {year_label} · Devise {data['currency']} · {data['counts']['in_order']} en ordre, {data['counts']['not_in_order']} non en ordre sur {data['counts']['students']}", st["Normal"]), Spacer(1, 8)]
    table = [["N°", "Matricule", "Élève", "Reste dû", "Périodes non réglées", "Situation", "Obs."]]
    for i, r in enumerate(rows, 1):
        table.append([str(i), r["matricule"] or "", Paragraph(r["student_name"] or "", small), _m(r["remaining"]), Paragraph(", ".join(r["missing"]) or "—", small), r["status_label"], ""])
    if len(table) == 1:
        table.append(["", "", "Tous les élèves sont en ordre.", "", "", "", ""])
    t = Table(table, repeatRows=1, colWidths=[24, 62, 150, 62, 150, 52, 44])
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F4E78")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                           ("FONTSIZE", (0, 0), (-1, -1), 8), ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c8d1dc")), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                           ("ALIGN", (3, 1), (3, -1), "RIGHT"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f5f8fc")])]))
    story += [t, Spacer(1, 10), Paragraph(f"Reste à recouvrer : {_m(data['remaining'])} {data['currency']} · Taux {data['rate']} %", st["Normal"])]
    doc.build(story); return out.getvalue()


def followup_xlsx(*, school, year_label, data):
    wb = Workbook(); ws = wb.active; ws.title = "Suivi financier"
    headers = ["N°", "Matricule", "Élève", "Situation", "Dû", "Réglé", "Reste dû", "Périodes non réglées"]
    for row, value, size in ((1, school.get("name", "École"), 15), (2, f"SUIVI FINANCIER — {data['class_label']}", 12), (3, f"{data['title']} · Année {year_label} · {data['currency']}", 10)):
        ws.merge_cells(f"A{row}:H{row}"); ws[f"A{row}"] = value; ws[f"A{row}"].font = Font(size=size, bold=row < 3); ws[f"A{row}"].alignment = Alignment(horizontal="center")
    for j, h in enumerate(headers, 1):
        c = ws.cell(5, j, h); c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="1F4E78"); c.alignment = Alignment(horizontal="center")
    rows = [r for r in data["rows"] if r["status"] != "NA"]
    for i, r in enumerate(rows, 6):
        vals = [i - 5, r["matricule"], r["student_name"], r["status_label"], float(Decimal(r["due"])), float(Decimal(r["settled"])), float(Decimal(r["remaining"])), ", ".join(r["missing"])]
        for j, v in enumerate(vals, 1):
            ws.cell(i, j, v)
        for j in (5, 6, 7):
            ws.cell(i, j).number_format = "#,##0.00"
        if r["status"] != "OK":
            ws.cell(i, 4).font = Font(bold=True, color="B42318")
    for j, w in enumerate([6, 14, 34, 14, 14, 14, 14, 44], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.freeze_panes = "A6"; ws.auto_filter.ref = f"A5:H{max(5, 5 + len(rows))}"; ws.sheet_view.showGridLines = False
    neutralize_formulas(wb); out = BytesIO(); wb.save(out); return out.getvalue()
