from docx import Document
from docx.shared import Pt,Mm,RGBColor
from docx.oxml import OxmlElement as X
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH
from pathlib import Path
from PIL import Image
import os
os.chdir(Path(__file__).parent)
doc=Document()
for e in list(doc.styles['Title'].element.iter(qn('w:pBdr'))):e.getparent().remove(e)
sec=doc.sections[0]
sec.page_width=Mm(210);sec.page_height=Mm(297)
sec.left_margin=sec.right_margin=Mm(18)
sec.top_margin=Mm(18);sec.bottom_margin=Mm(17);sec.header_distance=Mm(9);sec.footer_distance=Mm(8)
navy='172E47';green='006B69';muted='465F73';ink='192E3F'
def font(r,size=10.5,col=ink,b=False):
 r.font.name="Calibri";r.font.size=Pt(size);r.font.color.rgb=RGBColor.from_string(col);r.bold=b
 r._element.get_or_add_rPr().rFonts.set(qn('w:eastAsia'),'Microsoft YaHei')
 return r
def style(p,after=5,before=0,lh=17):
 a=p.paragraph_format;a.space_after=Pt(after);a.space_before=Pt(before);a.line_spacing=Pt(lh)
 a.widow_control=False
 p._p.get_or_add_pPr().append(X('w:snapToGrid'));p._p.pPr[-1].set(qn('w:val'),'0')
 return p
def para(s,size=10.5,col=ink,b=False,after=5,before=0,lh=17,sty=None):
 p=style(doc.add_paragraph(style=sty),after,before,lh);font(p.add_run(s),size,col,b)
 return p
h=style(sec.header.paragraphs[0],0,0,12);font(h.add_run("铁电压电解耦分析工作台   /   操作步骤、数据处理原理与结果复核            用户手册  •  桌面版  /  2026.12"),9,green,True)
f=style(sec.footer.paragraphs[0],0,0,12);f.alignment=2;font(f.add_run("Sample88   /   全部示例为独立合成数据                            铁电压电解耦分析工作台   /   "),8.5,muted)
field=X('w:fldSimple');field.set(qn('w:instr'),'PAGE');f._p.append(field)
def page(i,title,line):
 p=para(f'{i:02d}     /     '+line,10,green,True,5,0,15);p.paragraph_format.page_break_before=True
 para(title,20,navy,True,9,0,29,'Heading 1')
def sub(s):para(s,12,green,True,3,4,19,'Heading 2')
def body(s):para(s)
def eq(s):para(s,11,navy,True,6,1,18)
def tip(s):para(s,9.5,green,True,4,4,15)
def pic(n,c,width=171):
 path='fig/'+n+'.png'
 x,y=Image.open(path).size
 p=doc.add_paragraph();p.alignment=1;p.paragraph_format.space_after=Pt(1);p.paragraph_format.line_spacing=1.0
 p.add_run().add_picture(path,width=Mm(min(width,116*x/y)))
 para(c,9,muted,False,6,0,14)
def table(rows,widths):
 t=doc.add_table(rows=0,cols=len(widths));t.autofit=False
 for c,w in zip(t.columns,widths):c.width=Mm(w)
 for i,row in enumerate(rows):
  cells=t.add_row().cells
  for j,txt in enumerate(row):
   c=cells[j];c.width=Mm(widths[j]);el=X('w:shd');el.set(qn('w:fill'),navy if not i else ('ECF5F5' if i%2 else 'F5F8FB'));c._tc.get_or_add_tcPr().append(el)
   p=style(c.paragraphs[0],4,4,15);font(p.add_run(txt),9.5,'FFFFFF' if not i else ink,i==0 or j==0)
 para('',3,after=0,lh=3)
def ref(i,s,doi):
 p=para(f'[{i}]   '+s,9.6,ink,False,1,3,14)
 line=style(doc.add_paragraph(),4,0,13)
 link=X('w:hyperlink');link.set(qn('r:id'),doc.part.relate_to('https://doi.org/'+doi,'http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink',is_external=True))
 r=font(line.add_run('doi.org/'+doi),9.5,green,True);link.append(r._r);line._p.append(link)
for ln in Path('pages.txt').read_text(encoding='utf-8-sig').splitlines():
 if not ln.strip(): continue
 k,s=ln[0],ln[1:].strip()
 if k=='#':
  n,a,b=s.split('|');page(int(n),a,b)
 elif k=='!':para(s,26,'000000',True,9,12,38,'Title')
 elif k=='@':pic(*s.split('|'))
 elif k=='+':sub(s)
 elif k=='=':eq(s)
 elif k=='>':tip(s)
 elif k=='%':ref(*s.split('|'))
 elif k=='~':
  data=s.split('/ /');table([j.split('|') for j in data[1:]],[int(w) for w in data[0].split()])
 else:body(ln)
doc.core_properties.title='铁电压电解耦分析工作台使用说明书'
doc.core_properties.author='铁电压电解耦分析工作台'
doc.save('../../outputs/铁电压电解耦分析工作台-使用说明书.docx')
doc.save('../../outputs/R2-Manual.docx')

