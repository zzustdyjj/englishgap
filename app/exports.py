"""Offline renderers consume the same template document as HTML/preview.

No model calls, remote resources, account tokens or raw media paths in renderers.
"""
from io import BytesIO
from pathlib import Path
from threading import Lock
from xml.sax.saxutils import escape

_font_lock = Lock()


def paragraphs(doc):
    yield 'title', str(doc['title'])
    yield 'meta', f"共 {doc['shown']} 条学习记录"
    if not doc['groups']:
        yield 'body', '当前筛选条件下暂无学习记录。'
    for group in doc['groups']:
        if group['name']:
            yield 'group', str(group['name'])
        for item in group['items']:
            yield 'item', str(item['title'])
            for block in item['blocks']:
                value = block['value']
                if block['kind'] == 'audio':
                    value = f'含 {len(value)} 段原声，请在 App 内播放。'
                elif block['kind'] == 'image':
                    value = f'含 {len(value)} 张截图，请在 App 内查看。'
                elif isinstance(value, list):
                    value = '\n'.join(str(v) for v in value)
                label = block['label'] + '：' if block.get('show_label') else ''
                ai = '（AI 补充）' if block.get('ai') else ''
                yield 'body', label + str(value) + ai
    for warning in doc.get('warnings', []):
        yield 'meta', str(warning)


def render_docx(doc: dict) -> bytes:
    from docx import Document
    from docx.shared import Cm, Pt, RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    out = Document()
    section = out.sections[0]
    section.page_width, section.page_height = Cm(21), Cm(29.7)
    section.top_margin = section.bottom_margin = Cm(2)
    section.left_margin = section.right_margin = Cm(2)
    for style in out.styles:
        if style.type == 1:
            style.font.name = 'Noto Sans SC'
            style.font.color.rgb = RGBColor(0, 0, 0)
            fonts = style.element.get_or_add_rPr()
            east = OxmlElement('w:rFonts'); east.set(qn('w:eastAsia'), 'Noto Sans SC'); fonts.append(east)
    out.styles['Normal'].font.size = Pt(10.5)
    for kind, text in paragraphs(doc):
        p = out.add_paragraph(text, {'title': 'Title', 'group': 'Heading 1', 'item': 'Heading 2'}.get(kind, 'Normal'))
        p.paragraph_format.space_after = Pt(6)
    buf = BytesIO(); out.save(buf)
    return buf.getvalue()


def render_pdf(doc: dict) -> bytes:
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.enums import TA_LEFT
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph
    from reportlab.lib.pagesizes import A4
    with _font_lock:
        if 'SaturnNotes' not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont('SaturnNotes', str(Path(__file__).parent / 'fonts' / 'NotoSansSC.ttf')))
    styles = {kind: ParagraphStyle(kind, fontName='SaturnNotes', fontSize=size,
              leading=size*1.55, spaceAfter=7, alignment=TA_LEFT, wordWrap='CJK',
              keepWithNext=kind in {'title', 'group', 'item'})
              for kind, size in [('title', 20), ('group', 15), ('item', 12), ('body', 10), ('meta', 9)]}
    flow = [Paragraph(escape(text).replace('\n', '<br/>'), styles[kind]) for kind, text in paragraphs(doc)]
    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, leftMargin=48, rightMargin=48, topMargin=45,
                      bottomMargin=45, title=str(doc['title']), author='Saturn English').build(flow)
    return buf.getvalue()
