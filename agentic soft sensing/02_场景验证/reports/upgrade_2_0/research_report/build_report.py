"""Build V2.0 R&D deliverables from frozen historical artifacts; never reruns experiments."""
from __future__ import annotations

import base64
import csv
import hashlib
import html
import json
import re
import string
from pathlib import Path

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

from content import CHART_TEXT, FORMAL, MATRIX, REPORT_ID, SECTIONS, SUBTITLE, TITLE
from visuals import generate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FONT_SOURCE = Path('/usr/share/fonts/opentype/noto')
FIGURES = HERE / 'figures'
FONTS = HERE / 'fonts'
TABLES = HERE / 'tables'


def collect(value):
    if isinstance(value,str): return value
    if isinstance(value,dict): return ''.join(collect(v) for v in value.values())
    if isinstance(value,(list,tuple)): return ''.join(collect(v) for v in value)
    return ''


def build_fonts():
    FONTS.mkdir(exist_ok=True)
    text = string.printable + '，。；：！？（）【】《》、—–−→≤≥×²Δ·•％' + collect(SECTIONS) + CHART_TEXT + TITLE + SUBTITLE + REPORT_ID
    text += '目录 研发报告 历史成果 研究版 不授权生产部署 证据层级 真实外层 真实嵌套 合成/受控 页 / 第 页 图表与来源 研发报告 V2.0 研发成果 2026 12 14 历史成果只读汇编：真实外层冻结测试、真实嵌套矩阵与合成受控实验分层呈现。未重跑旧最终测试，未覆盖历史成果。研究版 · 不授权生产部署 · 8 张图 / 22 张表 阅读顺序：执行摘要 → 架构与协议 → 真实结果 → 合成/受控实验 → 消融与结论 → 复现索引 证据边界：真实跨设备/跨工艺未验证；现场运行未执行；字面 LLM 未运行。2.1 不混入本报告主结论。 历史成果只读汇编 · 研究版 / 不授权部署 ASS / 2.0 RESEARCH CONTENTS RESEARCH REPORT'
    outputs=[]
    for style in ['Regular','Bold']:
        source=TTFont(str(FONT_SOURCE/f'NotoSansCJK-{style}.ttc'),fontNumber=2,lazy=False)
        opts=Options(); opts.layout_features=[]; opts.hinting=False; opts.name_IDs=[0,1,2,3,4,5,6,13,14]; opts.name_languages=[0x409]; opts.recalc_bounds=True
        subsetter=Subsetter(options=opts); subsetter.populate(text=text); subsetter.subset(source)
        glyph_order=source.getGlyphOrder(); glyph_set=source.getGlyphSet(); glyphs={}; metrics={}
        for name in glyph_order:
            pen=TTGlyphPen(glyph_set); converter=Cu2QuPen(pen,max_err=1.0,reverse_direction=True); glyph_set[name].draw(converter); glyphs[name]=pen.glyph(); metrics[name]=source['hmtx'].metrics[name]
        family='Report CJK'; ps='ReportCJK-'+style
        builder=FontBuilder(unitsPerEm=source['head'].unitsPerEm,isTTF=True)
        builder.setupGlyphOrder(glyph_order); builder.setupCharacterMap(source.getBestCmap()); builder.setupGlyf(glyphs); builder.setupHorizontalMetrics(metrics)
        hhea=source['hhea']; os2=source['OS/2']
        builder.setupHorizontalHeader(ascent=hhea.ascent,descent=hhea.descent,lineGap=hhea.lineGap)
        builder.setupNameTable({'familyName':family,'styleName':style,'uniqueFontIdentifier':ps+'-Subset','fullName':family+' '+style,'psName':ps,'version':'Version 1.0','copyright':'Copyright 2010-2012, Google Corporation; SIL Open Font License 1.1','licenseDescription':'SIL Open Font License 1.1','licenseInfoURL':'https://openfontlicense.org/'})
        builder.setupOS2(sTypoAscender=os2.sTypoAscender,sTypoDescender=os2.sTypoDescender,sTypoLineGap=os2.sTypoLineGap,usWinAscent=os2.usWinAscent,usWinDescent=os2.usWinDescent,usWeightClass=os2.usWeightClass,fsSelection=os2.fsSelection)
        builder.setupPost(keepGlyphNames=False)
        builder.font['head'].macStyle=1 if style=='Bold' else 0
        target=FONTS/f'ReportCJK-{style}.ttf'; builder.save(str(target)); outputs.append(target)
    license_path=Path('/usr/share/doc/fonts-noto-cjk/copyright')
    if license_path.exists():
        text=license_path.read_text(); start=text.rfind('License: SIL-1.1\n'); end=text.find('\nLicense: GPL-3+',start)
        if start>=0 and end>=0: (FONTS/'OFL.txt').write_text('Copyright 2010-2012, Google Corporation\n\n'+text[start:end].replace('\n .','\n').replace('\n  ','\n'),encoding='utf-8')
    return tuple(outputs)


def markdown():
    def esc(s): return str(s).replace('|','\\|').replace('\n','<br>')
    lines=[f'# {TITLE}',f'## {SUBTITLE}','',f'> 研发报告 · {REPORT_ID} · 研究版；不授权生产部署。历史成果只读汇编，未重跑旧最终测试。','', '## 目录','']
    for sec in SECTIONS: lines.append(f'- [{sec["number"]} {sec["title"]}](#{sec["id"]})')
    lines.extend(['','---',''])
    for sec in SECTIONS:
        lines.extend([f'## {sec["number"]} {sec["title"]}',f'<a id="{sec["id"]}"></a>',''])
        for b in sec['blocks']:
            typ=b['type']
            if typ=='p': lines.extend([b['text'],''])
            elif typ=='note': lines.extend([f'> {b["text"]}',''])
            elif typ=='callout': lines.extend([f'> **{b["title"]}**：{b["text"]}',''])
            elif typ=='table':
                if b.get('caption'): lines.extend([f'**{b["caption"]}**',''])
                lines.append('| '+' | '.join(esc(x) for x in b['headers'])+' |'); lines.append('| '+' | '.join('---' for _ in b['headers'])+' |')
                for row in b['rows']: lines.append('| '+' | '.join(esc(x) for x in row)+' |')
                lines.append('')
            elif typ=='figure': lines.extend([f'![{b["caption"]}](figures/{b["key"]}.png)',f'*{b["caption"]}。{b["source"]}*',''])
            elif typ=='bullets': lines.extend(['- '+x for x in b['items']]+[''])
            elif typ=='code': lines.extend(['```bash',b['text'],'```',''])
    (HERE/'RESEARCH_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')


def html_report(fonts):
    def data(path,mime): return f'data:{mime};base64,'+base64.b64encode(path.read_bytes()).decode()
    fonts_css='\n'.join(f'@font-face{{font-family:ReportCJK;src:url({data(path,"font/ttf")}) format("truetype");font-style:normal;font-weight:{weight};font-display:swap;}}' for path,weight in zip(fonts,[400,700]))
    css='''
:root{--ink:#10243a;--muted:#475569;--teal:#00897b;--blue:#2563eb;--amber:#ea580c;--line:#dbe3ed;--paper:#f8fafc}*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;color:var(--ink);background:var(--paper);font-family:ReportCJK,"Noto Sans CJK SC","Microsoft YaHei",sans-serif;font-size:15px;line-height:1.75}a{color:var(--blue);text-decoration:none}a:hover{text-decoration:underline}.hero{background:linear-gradient(125deg,#10243a,#153a52 65%,#00897b);color:#fff;padding:62px max(30px,calc((100vw - 1180px)/2)) 48px}.hero .eyebrow{letter-spacing:.18em;font-size:12px;color:#93e4da}.hero h1{font-size:42px;line-height:1.18;margin:12px 0 8px}.hero h2{font-size:24px;font-weight:400;margin:0 0 18px}.hero p{max-width:820px;color:#dbeafe;margin:0}.badges{display:flex;gap:10px;margin-top:22px;flex-wrap:wrap}.badge{border:1px solid #6ee7b7;color:#d1fae5;padding:4px 12px;border-radius:999px;font-size:12px}.layout{max-width:1240px;margin:0 auto;display:grid;grid-template-columns:245px minmax(0,1fr);gap:30px;padding:28px 25px 50px}nav{position:sticky;top:18px;align-self:start;background:#fff;border:1px solid var(--line);border-radius:12px;padding:18px}nav h2{font-size:13px;margin:0 0 9px;color:var(--muted)}nav a{display:block;padding:6px 0;font-size:12px;color:var(--ink)}nav a span{color:var(--teal);font-weight:700;margin-right:6px}main{min-width:0}section{background:#fff;border:1px solid var(--line);border-radius:14px;padding:28px 30px;margin-bottom:24px;scroll-margin-top:18px}section h2{margin:5px 0 16px;font-size:26px;line-height:1.3}section .kicker{font-size:11px;font-weight:700;letter-spacing:.1em;color:var(--teal)}p{margin:12px 0}figure{margin:18px 0 20px}figure img{display:block;width:100%;height:auto;border:1px solid var(--line);border-radius:8px;background:#fff}figcaption{font-size:12px;color:var(--muted);margin-top:7px}.table-wrap{overflow-x:auto;margin:17px 0}table{border-collapse:collapse;width:100%;font-size:12px;line-height:1.45}caption{text-align:left;font-weight:700;font-size:13px;margin:0 0 7px}th,td{padding:8px 10px;border:1px solid var(--line);vertical-align:top}th{background:var(--ink);color:#fff;font-weight:700}tbody tr:nth-child(even){background:#f8fafc}.callout{border-left:4px solid var(--blue);background:#eff6ff;padding:12px 15px;margin:16px 0;border-radius:0 8px 8px 0}.callout.warning{border-color:var(--amber);background:#fff7ed}.callout.good{border-color:var(--teal);background:#ecfdf5}.callout strong{display:block;margin-bottom:3px}.note{font-size:12px;color:var(--muted);border-left:3px solid #94a3b8;padding-left:10px}ul{padding-left:22px}li{margin:6px 0}pre{white-space:pre-wrap;word-break:break-word;background:#0f172a;color:#e2e8f0;padding:14px;border-radius:8px;font:12px/1.6 ui-monospace,monospace}.footer{max-width:1180px;margin:0 auto 30px;padding:0 25px;color:var(--muted);font-size:12px}@media(max-width:950px){.layout{grid-template-columns:1fr}nav{position:static}nav a{display:inline-block;margin-right:14px}.hero h1{font-size:34px}}@media(max-width:600px){section{padding:18px 16px}.hero{padding:38px 20px}.hero h1{font-size:29px}.hero h2{font-size:18px}.layout{padding:18px 10px}table{font-size:11px}th,td{padding:6px}}@media print{body{background:#fff}nav{display:none}.layout{display:block;padding:0;max-width:none}section{border:0;border-radius:0;break-before:page;margin:0;padding:20px 0}figure{break-inside:avoid}table{break-inside:avoid}.hero{print-color-adjust:exact;-webkit-print-color-adjust:exact}}
'''
    def render(b):
        typ=b['type']; esc=lambda x:html.escape(str(x))
        if typ=='p': return '<p>'+esc(b['text'])+'</p>'
        if typ=='note': return '<p class="note">'+esc(b['text'])+'</p>'
        if typ=='callout': return f'<aside class="callout {b["tone"]}"><strong>{esc(b["title"])}</strong>{esc(b["text"])}</aside>'
        if typ=='table':
            head='<tr>'+''.join('<th>'+esc(x)+'</th>' for x in b['headers'])+'</tr>'
            rows=''.join('<tr>'+''.join('<td>'+esc(x)+'</td>' for x in row)+'</tr>' for row in b['rows'])
            cap='<caption>'+esc(b['caption'])+'</caption>' if b.get('caption') else ''
            return '<div class="table-wrap"><table>'+cap+'<thead>'+head+'</thead><tbody>'+rows+'</tbody></table></div>'
        if typ=='figure': return f'<figure><img src="{data(FIGURES/(b["key"]+".png"),"image/png")}" alt="{esc(b["caption"])}"><figcaption><strong>{esc(b["caption"])}</strong>。{esc(b["source"])}</figcaption></figure>'
        if typ=='bullets': return '<ul>'+''.join('<li>'+esc(x)+'</li>' for x in b['items'])+'</ul>'
        if typ=='code': return '<pre>'+esc(b['text'])+'</pre>'
        return ''
    nav=''.join(f'<a href="#{s["id"]}"><span>{s["number"]}</span>{html.escape(s["title"])}</a>' for s in SECTIONS)
    sections=''.join(f'<section id="{s["id"]}"><div class="kicker">{html.escape(s["kicker"])}</div><h2>{s["number"]}　{html.escape(s["title"])}</h2>'+''.join(render(b) for b in s['blocks'])+'</section>' for s in SECTIONS)
    out=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(TITLE)} · 研发报告</title><style>{fonts_css}{css}</style></head><body><header class="hero"><div class="eyebrow">{html.escape(REPORT_ID)} / RESEARCH REPORT</div><h1>{html.escape(TITLE)}</h1><h2>{html.escape(SUBTITLE)}</h2><p>历史成果只读汇编：真实外层冻结测试、真实嵌套矩阵与合成受控实验分层呈现。未重跑旧最终测试，未覆盖历史成果。</p><div class="badges"><span class="badge">研究版</span><span class="badge">不授权生产部署</span><span class="badge">8 张图 / 22 张表</span></div></header><div class="layout"><nav><h2>目录 / CONTENTS</h2>{nav}</nav><main>{sections}</main></div><div class="footer">Agentic Soft Sensing 2.0 · 历史成果只读汇编 · 2.1 不混入主结论</div></body></html>'''
    (HERE/'RESEARCH_REPORT.html').write_text(out,encoding='utf-8')


def pdf_report(fonts):
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    pdfmetrics.registerFont(TTFont('ReportCJK',str(fonts[0]))); pdfmetrics.registerFont(TTFont('ReportCJKBold',str(fonts[1]))); pdfmetrics.registerFontFamily('ReportCJK',normal='ReportCJK',bold='ReportCJKBold',italic='ReportCJK',boldItalic='ReportCJKBold')
    navy=colors.HexColor('#10243A'); teal=colors.HexColor('#00897B'); slate=colors.HexColor('#475569'); line=colors.HexColor('#DBE3ED'); pale=colors.HexColor('#F8FAFC'); orange=colors.HexColor('#EA580C')
    base=getSampleStyleSheet(); W,H=A4; left=43; right=43; width=W-left-right
    styles={
        'cover_title':ParagraphStyle('cover_title',parent=base['Normal'],fontName='ReportCJKBold',fontSize=34,leading=42,textColor=navy,spaceAfter=13,wordWrap='CJK'),
        'cover_sub':ParagraphStyle('cover_sub',parent=base['Normal'],fontName='ReportCJK',fontSize=19,leading=29,textColor=slate,spaceAfter=18,wordWrap='CJK'),
        'cover_meta':ParagraphStyle('cover_meta',parent=base['Normal'],fontName='ReportCJK',fontSize=10,leading=16,textColor=teal,spaceAfter=8,wordWrap='CJK'),
        'kicker':ParagraphStyle('kicker',parent=base['Normal'],fontName='ReportCJKBold',fontSize=8,leading=11,textColor=teal,spaceAfter=5,wordWrap='CJK'),
        'title':ParagraphStyle('title',parent=base['Normal'],fontName='ReportCJKBold',fontSize=21,leading=29,textColor=navy,spaceAfter=13,wordWrap='CJK'),
        'p':ParagraphStyle('p',parent=base['Normal'],fontName='ReportCJK',fontSize=9.3,leading=14,textColor=navy,spaceAfter=7,wordWrap='CJK',splitLongWords=1),
        'note':ParagraphStyle('note',parent=base['Normal'],fontName='ReportCJK',fontSize=8.1,leading=11.5,textColor=slate,spaceBefore=4,spaceAfter=7,wordWrap='CJK',splitLongWords=1),
        'caption':ParagraphStyle('caption',parent=base['Normal'],fontName='ReportCJKBold',fontSize=8.4,leading=12,textColor=navy,spaceBefore=4,spaceAfter=4,wordWrap='CJK'),
        'source':ParagraphStyle('source',parent=base['Normal'],fontName='ReportCJK',fontSize=7.2,leading=10,textColor=slate,spaceAfter=7,wordWrap='CJK'),
        'cell':ParagraphStyle('cell',parent=base['Normal'],fontName='ReportCJK',fontSize=8.1,leading=10.7,textColor=navy,wordWrap='CJK',splitLongWords=1),
        'header':ParagraphStyle('header',parent=base['Normal'],fontName='ReportCJKBold',fontSize=8.1,leading=10.7,textColor=colors.white,wordWrap='CJK',splitLongWords=1),
        'call_title':ParagraphStyle('call_title',parent=base['Normal'],fontName='ReportCJKBold',fontSize=9.3,leading=13,textColor=navy,spaceAfter=3,wordWrap='CJK'),
        'call':ParagraphStyle('call',parent=base['Normal'],fontName='ReportCJK',fontSize=8.8,leading=12.7,textColor=navy,wordWrap='CJK'),
        'code':ParagraphStyle('code',parent=base['Normal'],fontName='ReportCJK',fontSize=8,leading=12,textColor=navy,wordWrap='CJK',splitLongWords=1),
        'bullet':ParagraphStyle('bullet',parent=base['Normal'],fontName='ReportCJK',fontSize=9,leading=13.4,textColor=navy,leftIndent=11,firstLineIndent=-8,spaceAfter=4,wordWrap='CJK'),
    }
    def P(text,style='p'): return Paragraph(html.escape(str(text)).replace('\n','<br/>'),styles[style])
    def table(b):
        data=[[P(x,'header') for x in b['headers']]]+[[P(x,'cell') for x in row] for row in b['rows']]
        fractions=b.get('widths') or [100/len(b['headers'])]*len(b['headers']); cols=[width*x/100 for x in fractions]
        t=Table(data,colWidths=cols,repeatRows=1,hAlign='LEFT')
        cmds=[('BACKGROUND',(0,0),(-1,0),navy),('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),6),('RIGHTPADDING',(0,0),(-1,-1),6),('TOPPADDING',(0,0),(-1,-1),5),('BOTTOMPADDING',(0,0),(-1,-1),5),('LINEBELOW',(0,0),(-1,0),0.5,navy),('LINEBELOW',(0,1),(-1,-1),0.35,line)]
        for i in range(1,len(data)):
            if i%2==0: cmds.append(('BACKGROUND',(0,i),(-1,i),pale))
        t.setStyle(TableStyle(cmds)); return t
    def block(b):
        typ=b['type']
        if typ=='p': return [P(b['text'])]
        if typ=='note': return [P(b['text'],'note')]
        if typ=='callout':
            fill={'warning':'#FFF7ED','good':'#ECFDF5','info':'#EFF6FF'}[b.get('tone','info')]; edge={'warning':orange,'good':teal,'info':colors.HexColor('#2563EB')}[b.get('tone','info')]
            inner=[P(b['title'],'call_title'),P(b['text'],'call')]; t=Table([[inner]],colWidths=[width]); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),colors.HexColor(fill)),('BOX',(0,0),(-1,-1),0.3,colors.HexColor(fill)),('LINEBEFORE',(0,0),(0,0),2.5,edge),('LEFTPADDING',(0,0),(-1,-1),10),('RIGHTPADDING',(0,0),(-1,-1),10),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),7)])); return [t,Spacer(1,7)]
        if typ=='table': return ([P(b['caption'],'caption')] if b.get('caption') else [])+[table(b),Spacer(1,7)]
        if typ=='figure':
            path=FIGURES/(b['key']+'.png'); iw,ih=ImageReader(str(path)).getSize(); max_h={'architecture':195,'outer':195,'nested':270,'diagnosis':185,'knowledge':180,'events':185,'transfer':175,'safety':180}.get(b['key'],190); scale=min(width/iw,max_h/ih); img=Image(str(path),width=iw*scale,height=ih*scale); img.hAlign='CENTER'
            return [img,P(b['caption'],'caption'),P(b['source'],'source')]
        if typ=='bullets': return [P('• '+x,'bullet') for x in b['items']]
        if typ=='code':
            t=Table([[P(b['text'],'code')]],colWidths=[width]); t.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,-1),pale),('BOX',(0,0),(-1,-1),0.4,line),('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),8),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6)])); return [t,Spacer(1,7)]
        return []
    def page(c,doc):
        n=doc.page
        if n==1: return
        c.setStrokeColor(line); c.setLineWidth(.5); c.line(left,H-34,W-right,H-34); c.line(left,34,W-right,34)
        c.setFillColor(slate); c.setFont('ReportCJK',7.2); c.drawString(left,H-24,'ASS / 2.0 RESEARCH'); c.drawRightString(W-right,H-24,REPORT_ID); c.drawString(left,22,'历史成果只读汇编 · 研究版 / 不授权部署'); c.drawRightString(W-right,22,f'{n:02d}')
    toc_rows=[]
    for i in range(7):
        row=[]
        for j in [i,i+7]:
            if j<len(SECTIONS):
                s=SECTIONS[j]; row.append(P(f'{s["number"]}　{s["title"]}  ·  {j+2:02d}','cell'))
            else: row.append(P('','cell'))
        toc_rows.append(row)
    toc=Table(toc_rows,colWidths=[width/2,width/2]); toc.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),5),('RIGHTPADDING',(0,0),(-1,-1),5),('TOPPADDING',(0,0),(-1,-1),4),('BOTTOMPADDING',(0,0),(-1,-1),4),('LINEBELOW',(0,0),(-1,-1),.3,line)]))
    story=[Spacer(1,70),P(REPORT_ID+' / RESEARCH REPORT','cover_meta'),P(TITLE,'cover_title'),P(SUBTITLE,'cover_sub'),Spacer(1,14),P('历史成果只读汇编：真实外层冻结测试、真实嵌套矩阵与合成受控实验分层呈现。未重跑旧最终测试，未覆盖历史成果。','p'),Spacer(1,18),P('研究版 · 不授权生产部署 · 8 张图 / 22 张表','cover_meta'),Spacer(1,20),P('阅读顺序：执行摘要 → 架构与协议 → 真实结果 → 合成/受控实验 → 消融与结论 → 复现索引','p'),Spacer(1,6),P('证据边界：真实跨设备/跨工艺未验证；现场运行未执行；字面 LLM 未运行。2.1 不混入本报告主结论。','note'),Spacer(1,18),P('目录 / CONTENTS','caption'),toc,PageBreak()]
    for sec in SECTIONS:
        story.extend([P(sec['kicker'],'kicker'),P(sec['number']+'　'+sec['title'],'title')])
        for b in sec['blocks']: story.extend(block(b))
        if sec is not SECTIONS[-1]: story.append(PageBreak())
    doc=SimpleDocTemplate(str(HERE/'RESEARCH_REPORT.pdf'),pagesize=A4,leftMargin=left,rightMargin=right,topMargin=48,bottomMargin=48,title=TITLE+' 研发报告',author='Agentic Soft Sensing Research',subject=SUBTITLE)
    doc.build(story,onFirstPage=page,onLaterPages=page)


def docx_report():
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor
    doc=Document(); sec=doc.sections[0]; sec.page_width=Inches(8.27); sec.page_height=Inches(11.69); sec.top_margin=Inches(.65); sec.bottom_margin=Inches(.62); sec.left_margin=Inches(.62); sec.right_margin=Inches(.62)
    navy='10243A'; teal='00897B'; slate='475569'; line='DBE3ED'
    def font(run,size=None,bold=None,color=None,east='Noto Sans CJK SC'):
        run.font.name='Arial'; run.font.size=Pt(size) if size else run.font.size; run.font.bold=bold if bold is not None else run.font.bold; run.font.color.rgb=RGBColor.from_string(color) if color else run.font.color.rgb
        rpr=run._element.get_or_add_rPr(); rf=rpr.rFonts
        if rf is None: rf=OxmlElement('w:rFonts'); rpr.insert(0,rf)
        rf.set(qn('w:eastAsia'),east); rf.set(qn('w:ascii'),'Arial'); rf.set(qn('w:hAnsi'),'Arial')
    def p(text,style=None,size=10,bold=False,color=navy):
        para=doc.add_paragraph(style=style); run=para.add_run(text); font(run,size,bold,color); para.paragraph_format.space_after=Pt(6); para.paragraph_format.line_spacing=1.15; return para
    def shade(cell,color):
        tcPr=cell._tc.get_or_add_tcPr(); el=OxmlElement('w:shd'); el.set(qn('w:fill'),color); tcPr.append(el)
    def table(b):
        if b.get('caption'): p(b['caption'],size=9,bold=True)
        t=doc.add_table(rows=1,cols=len(b['headers'])); t.alignment=WD_TABLE_ALIGNMENT.CENTER; t.style='Table Grid'; t.autofit=False
        widths=b.get('widths') or [100/len(b['headers'])]*len(b['headers'])
        for i,w in enumerate(widths): t.columns[i].width=Inches(7.03*w/100)
        for i,h in enumerate(b['headers']):
            c=t.rows[0].cells[i]; c.width=Inches(7.03*widths[i]/100); shade(c,navy); c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER; run=c.paragraphs[0].add_run(h); font(run,8.3,True,'FFFFFF')
        for ri,row in enumerate(b['rows']):
            cells=t.add_row().cells
            for i,x in enumerate(row):
                c=cells[i]; c.width=Inches(7.03*widths[i]/100); c.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.TOP
                if ri%2==1: shade(c,'F8FAFC')
                run=c.paragraphs[0].add_run(x); font(run,8.3,False,navy); c.paragraphs[0].paragraph_format.space_after=Pt(2); c.paragraphs[0].paragraph_format.line_spacing=1.08
        trPr=t.rows[0]._tr.get_or_add_trPr(); rep=OxmlElement('w:tblHeader'); rep.set(qn('w:val'),'true'); trPr.append(rep)
        doc.add_paragraph().paragraph_format.space_after=Pt(2)
    def figure(b):
        from PIL import Image as PILImage
        path=FIGURES/(b['key']+'.png'); iw,ih=PILImage.open(path).size; max_h={'architecture':2.4,'outer':2.5,'nested':3.3,'diagnosis':2.4,'knowledge':2.3,'events':2.4,'transfer':2.2,'safety':2.3}.get(b['key'],2.5); width=min(7.0,max_h*iw/ih); para=doc.add_paragraph(); para.alignment=WD_ALIGN_PARAGRAPH.CENTER; para.add_run().add_picture(str(path),width=Inches(width)); p(b['caption'],size=9,bold=True); p(b['source'],size=8,color=slate)
    def block(b):
        typ=b['type']
        if typ=='p': p(b['text'])
        elif typ=='note': p(b['text'],size=8.5,color=slate)
        elif typ=='callout':
            p(b['title'],size=10,bold=True,color=teal if b.get('tone')=='good' else 'EA580C' if b.get('tone')=='warning' else '2563EB'); p(b['text'],size=9.2)
        elif typ=='table': table(b)
        elif typ=='figure': figure(b)
        elif typ=='bullets':
            for x in b['items']: p('• '+x,size=9.3)
        elif typ=='code': p(b['text'],size=8.5,color=slate)
    h=sec.header.paragraphs[0]; h.alignment=WD_ALIGN_PARAGRAPH.RIGHT; run=h.add_run('ASS / 2.0 RESEARCH · '+REPORT_ID); font(run,8,False,slate)
    foot=sec.footer.paragraphs[0]; foot.alignment=WD_ALIGN_PARAGRAPH.CENTER; run=foot.add_run('历史成果只读汇编 · 研究版 / 不授权部署  |  '); font(run,8,False,slate); fld=OxmlElement('w:fldSimple'); fld.set(qn('w:instr'),'PAGE'); foot._p.append(fld)
    doc.core_properties.title=TITLE+' 研发报告'; doc.core_properties.subject=SUBTITLE; doc.core_properties.author='Agentic Soft Sensing Research'; doc.core_properties.keywords='Agentic Soft Sensing; V2.0; 研发报告; 研究版'
    p(REPORT_ID+' / RESEARCH REPORT',size=11,bold=True,color=teal); doc.add_paragraph().paragraph_format.space_after=Pt(18); p(TITLE,size=32,bold=True); p(SUBTITLE,size=18,color=slate); doc.add_paragraph().paragraph_format.space_after=Pt(18); p('历史成果只读汇编：真实外层冻结测试、真实嵌套矩阵与合成受控实验分层呈现。未重跑旧最终测试，未覆盖历史成果。',size=11); p('研究版 · 不授权生产部署 · 8 张图 / 22 张表',size=11,bold=True,color=teal); doc.add_paragraph().paragraph_format.space_after=Pt(18); p('阅读顺序：执行摘要 → 架构与协议 → 真实结果 → 合成/受控实验 → 消融与结论 → 复现索引',size=10); p('证据边界：真实跨设备/跨工艺未验证；现场运行未执行；字面 LLM 未运行。2.1 不混入本报告主结论。',size=9,color=slate); p('目录 / CONTENTS',size=10,bold=True,color=teal)
    for i in range(7):
        entries=[]
        for j in [i,i+7]:
            if j<len(SECTIONS):
                s=SECTIONS[j]; entries.append(f'{s["number"]}　{s["title"]}  ·  {j+2:02d}')
        para=doc.add_paragraph(); para.paragraph_format.tab_stops.add_tab_stop(Inches(3.5)); para.paragraph_format.space_after=Pt(2); run=para.add_run('\t'.join(entries)); font(run,8.3,False,navy)
    doc.add_page_break()
    for secx in SECTIONS:
        if secx is not SECTIONS[0]: doc.add_page_break()
        p(secx['kicker'],size=8,bold=True,color=teal); p(secx['number']+'　'+secx['title'],size=20,bold=True)
        for b in secx['blocks']: block(b)
    doc.save(HERE/'RESEARCH_REPORT.docx')


def export_tables():
    TABLES.mkdir(exist_ok=True)
    index=[]
    for sec in SECTIONS:
        for b in sec['blocks']:
            if b['type']!='table': continue
            m=re.match(r'表\s*(\d+)',b['caption']); n=int(m.group(1)); path=TABLES/f'table_{n:02d}.csv'
            with path.open('w',newline='',encoding='utf-8-sig') as fh:
                w=csv.writer(fh); w.writerow(b['headers']); w.writerows(b['rows'])
            index.append({'table':n,'caption':b['caption'],'file':str(path.relative_to(HERE)),'section':sec['id']})
    (TABLES/'index.json').write_text(json.dumps(index,ensure_ascii=False,indent=2),encoding='utf-8')


def manifest():
    source=[ROOT/'results.json',ROOT/'validation_audit.json',ROOT/'test_metrics.csv',ROOT/'full_matrix'/'matrix_results.json',ROOT/'full_matrix'/'real_e8.csv',ROOT/'full_matrix'/'real_e6.csv',ROOT/'full_matrix'/'real_e7.csv',ROOT/'full_matrix'/'synthetic_summary.csv',ROOT/'full_matrix'/'architecture.json',ROOT/'full_matrix'/'coverage.json']
    outputs=[HERE/'RESEARCH_REPORT.md',HERE/'RESEARCH_REPORT.html',HERE/'RESEARCH_REPORT.pdf',HERE/'RESEARCH_REPORT.docx']+sorted(FIGURES.glob('*'))+sorted(TABLES.glob('*'))+sorted(FONTS.glob('*'))
    data={'report_id':REPORT_ID,'title':TITLE,'subtitle':SUBTITLE,'source_only':True,'experiments_rerun':False,'historical_reports_overwritten':False,'formal_run_id':FORMAL['manifest']['run_id'],'matrix_run_id':MATRIX['manifest']['run_id'],'source_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in source},'outputs':{str(p.relative_to(HERE)):{'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()} for p in outputs}}
    (HERE/'REPORT_MANIFEST.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')


def main():
    fonts=build_fonts(); generate(FIGURES,fonts); markdown(); html_report(fonts); pdf_report(fonts); docx_report(); export_tables(); manifest(); print('Built V2.0 report:',HERE)


if __name__=='__main__': main()
