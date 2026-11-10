from io import BytesIO
from datetime import datetime
import pytest
from docx import Document
from pypdf import PdfReader
from test_flow import client
from app.db import SessionLocal
from app.tutor.features import set_feature


def sample_doc():
    return {'title': '我的英语笔记', 'total': 1, 'shown': 1, 'generated_at': datetime(2026, 11, 10), 'warnings': [],
            'groups': [{'name': '表达', 'items': [{'title': 'Wait for me.', 'blocks': [
                {'source': 'source_texts', 'kind': 'text', 'value': '等我一下 <script>不是指令</script>', 'label': '场景', 'show_label': True, 'style': 'paragraph', 'ai': False},
                {'source': 'audios', 'kind': 'audio', 'value': ['private.wav'], 'label': '原声', 'show_label': True, 'style': 'line', 'ai': False}]}]}]}


def test_docx_editable_chinese_and_no_private_paths():
    from app.exports import render_docx
    doc = Document(BytesIO(render_docx(sample_doc())))
    text = '\n'.join(p.text for p in doc.paragraphs)
    assert 'Wait for me.' in text and '等我一下' in text
    assert '<script>不是指令</script>' in text
    assert 'private.wav' not in text


def test_pdf_signature_chinese_and_long_notes():
    from app.exports import render_pdf
    doc = sample_doc()
    doc['groups'][0]['items'] *= 65
    data = render_pdf(doc)
    assert data.startswith(b'%PDF-')
    pdf = PdfReader(BytesIO(data))
    assert len(pdf.pages) > 1
    assert '等我一下' in ''.join(p.extract_text() for p in pdf.pages)


def test_empty_exports_are_readable():
    from app.exports import render_pdf, render_docx
    doc = sample_doc(); doc.update(groups=[], total=0, shown=0)
    assert '暂无' in ''.join(p.text for p in Document(BytesIO(render_docx(doc))).paragraphs)
    assert '暂无' in PdfReader(BytesIO(render_pdf(doc))).pages[0].extract_text()


def test_pdf_and_word_routes_with_feature_gate():
    with SessionLocal() as db:
        set_feature(db, 'exports', True); db.commit()
    try:
        assert client.get('/api/export?format=docx').content[:2] == b'PK'
        pdf = client.get('/api/export?format=pdf')
        assert pdf.headers['content-type'] == 'application/pdf'
        assert pdf.content.startswith(b'%PDF-')
        assert client.get('/api/export?format=print').headers['content-type'].startswith('text/html')
    finally:
        with SessionLocal() as db:
            set_feature(db, 'exports', False); db.commit()


def test_template_spreadsheet_cells_are_text_not_formulas():
    from app import templating
    from openpyxl import load_workbook
    doc = sample_doc()
    doc['groups'][0]['items'][0]['title'] = '=HYPERLINK("https://example.org")'
    spec = {'group_by': 'none', 'blocks': []}
    book = load_workbook(BytesIO(templating.render_xlsx(doc, spec)))
    assert book.active['A2'].data_type == 's'
