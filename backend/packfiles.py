"""Audit pack files: one PDF (cover, contents, reports, schedule of edits, sign-off) and one Excel workbook (a sheet per report).
Input is the pack's report list in auditpack's common shape (values may be strings, as stored in a final pack's snapshot)."""
import io
import datetime
from decimal import Decimal, InvalidOperation

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import BaseDocTemplate, Frame, Image, PageTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak, NextPageTemplate, KeepTogether

WIDE = {'gl', 'journals', 'debtors', 'creditors', 'edits'}          # landscape pages
EDIT_MARK = '*'


def _dec(v):
    if v in (None, ''): return None
    try: return Decimal(str(v))
    except InvalidOperation: return None


def _money(v, sym=''):
    d = _dec(v)
    if d is None: return ''
    s = f'{abs(d):,.2f}'
    return f'({s})' if d < 0 else s


def _qty(v):
    d = _dec(v)
    if d is None: return ''
    return f'{d:,.4f}'.rstrip('0').rstrip('.')


def _cell(col, v):
    k = col['kind']
    return _money(v) if k == 'money' else _qty(v) if k == 'qty' else ('' if v is None else str(v))


def _date(v):
    if not v: return ''
    if isinstance(v, str):
        try: v = datetime.date.fromisoformat(v[:10])
        except ValueError: return v
    return v.strftime('%d %B %Y')


def _logo(url):
    """The company's logo, at most 60 x 22 mm, or None."""
    if not url: return None
    import printing
    try: raw = printing.logo_bytes(url); w, h = printing.picture(raw).size
    except Exception: return None                 # a pack must still download if a restored logo is damaged
    k = min(60 * mm / w, 22 * mm / h)
    return Image(io.BytesIO(raw), width=w * k, height=h * k, hAlign='LEFT')


# ---------------------------------------------------------------- PDF
def pdf(meta, co, reps):
    buf = io.BytesIO()
    final = meta['status'] == 'final'
    ss = getSampleStyleSheet()
    H1 = ParagraphStyle('h1', parent=ss['Title'], fontSize=20, leading=24, alignment=0, spaceAfter=4)
    H2 = ParagraphStyle('h2', parent=ss['Heading2'], fontSize=13, leading=16, spaceAfter=2)
    SUB = ParagraphStyle('sub', parent=ss['Normal'], fontSize=9, textColor=colors.HexColor('#555555'), spaceAfter=8)
    BODY = ParagraphStyle('body', parent=ss['Normal'], fontSize=9.5, leading=13)
    CELL = ParagraphStyle('cell', parent=ss['Normal'], fontSize=8, leading=10)
    WARN = ParagraphStyle('warn', parent=BODY, textColor=colors.HexColor('#b42318'))
    period = f'{_date(meta["date_from"])} to {_date(meta["date_to"])}'

    def decorate(canvas, doc):
        canvas.saveState()
        w, h = canvas._pagesize
        canvas.setFont('Helvetica', 7.5); canvas.setFillColor(colors.HexColor('#666666'))
        canvas.drawString(15 * mm, 10 * mm, f'{co["name"]} · {meta["title"]}')
        canvas.drawRightString(w - 15 * mm, 10 * mm, f'Page {doc.page}')
        if not final:
            canvas.setFont('Helvetica-Bold', 60); canvas.setFillColor(colors.Color(0.85, 0.1, 0.1, alpha=0.08))
            canvas.translate(w / 2, h / 2); canvas.rotate(35); canvas.drawCentredString(0, 0, 'DRAFT')
        canvas.restoreState()

    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=15 * mm, bottomMargin=16 * mm,
                          title=meta['title'], author=co['name'])
    pw, ph = A4
    doc.addPageTemplates([
        PageTemplate(id='portrait', pagesize=A4, frames=[Frame(15 * mm, 16 * mm, pw - 30 * mm, ph - 31 * mm, id='p')], onPage=decorate),
        PageTemplate(id='landscape', pagesize=landscape(A4), frames=[Frame(15 * mm, 16 * mm, ph - 30 * mm, pw - 31 * mm, id='l')], onPage=decorate),
    ])
    story = []
    # cover
    addr = ', '.join(x for x in (co.get('address1'), co.get('address2'), co.get('city'), co.get('country')) if x)
    logo = _logo(co.get('logo'))
    story += [Spacer(1, 12 * mm), logo, Spacer(1, 6 * mm)] if logo else [Spacer(1, 40 * mm)]
    story += [Paragraph(co['name'], H1),
              Paragraph(' · '.join(x for x in (co.get('reg_no') and f'Registration {co["reg_no"]}', addr) if x), SUB), Spacer(1, 10 * mm),
              Paragraph(meta['title'], H2), Paragraph(f'Period: {period}', BODY),
              Paragraph(f'Status: <b>{"FINAL" if final else "DRAFT (not yet final)"}</b>' + (f', finalised by {meta.get("finalized_by_name")} on {_date(meta.get("finalized_at"))}' if final else ''), BODY),
              Paragraph(f'Currency: {co.get("currency_symbol") or ""}. Negative amounts are shown in brackets.', BODY), Spacer(1, 8 * mm)]
    if meta.get('cover_note'): story += [Paragraph('Notes', H2), Paragraph(meta['cover_note'].replace('\n', '<br/>'), BODY), Spacer(1, 6 * mm)]
    n_edits = sum(1 for r in reps if r['key'] == 'edits' for x in r['rows'] if x['kind'] == 'line')
    story += [Paragraph('Contents', H2)] + [Paragraph(f'{i}. {r["title"]}', BODY) for i, r in enumerate(reps, 1)] + [Paragraph(f'{len(reps) + 1}. Sign-off', BODY)]
    story += [Spacer(1, 6 * mm), Paragraph(
        f'{n_edits} change{"s" if n_edits != 1 else ""} to figures or wording, each listed in the schedule of edits and marked {EDIT_MARK} where it appears.'
        if n_edits else 'Every figure in this pack is exactly as recorded in the ledger; nothing was changed.', BODY)]

    for rep in reps:
        wide = rep['key'] in WIDE
        story += [NextPageTemplate('landscape' if wide else 'portrait'), PageBreak()]
        story += [Paragraph(rep['title'], H2), Paragraph(f'{co["name"]} · {rep["subtitle"]}', SUB)]
        for w in rep.get('warnings') or []: story.append(Paragraph(f'Warning: {w}', WARN))
        cols = rep['columns']
        HEADR = ParagraphStyle('hr', parent=CELL, fontName='Helvetica-Bold', alignment=2)
        HEADL = ParagraphStyle('hl', parent=CELL, fontName='Helvetica-Bold')
        head = [Paragraph(c['label'], HEADR if c['kind'] in ('money', 'qty') else HEADL) for c in cols]   # long period headings wrap
        data, styles = [head], []
        for r in rep['rows']:
            if r.get('hidden'): continue
            i = len(data)
            if r['kind'] == 'heading':
                data.append([Paragraph(f'<b>{r["label"]}</b>', CELL)] + [''] * (len(cols) - 1)); styles.append(('SPAN', (0, i), (-1, i)))
                styles.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor('#f1f3f5'))); continue
            if r['kind'] == 'note':
                data.append([Paragraph(f'<i>{r["label"]}</i>', CELL)] + [''] * (len(cols) - 1)); styles.append(('SPAN', (0, i), (-1, i))); continue
            row = []
            for c in cols:
                v = r['label'] if c['key'] == 'label' else _cell(c, r['cells'].get(c['key']))
                if c['key'] in (r.get('edited') or {}): v += f' {EDIT_MARK}'
                if c['key'] == 'label' and r.get('label_original'): v += f' {EDIT_MARK}'
                row.append(Paragraph(v, CELL) if c['kind'] == 'text' else v)
            data.append(row)
            if r['kind'] in ('total', 'grand'):
                styles += [('FONTNAME', (0, i), (-1, i), 'Helvetica-Bold'), ('LINEABOVE', (0, i), (-1, i), 0.6, colors.black)]
                if r['kind'] == 'grand': styles.append(('LINEBELOW', (0, i), (-1, i), 1.2, colors.black))
        avail = (ph if wide else pw) - 30 * mm
        widths = []
        num = [c for c in cols if c['kind'] in ('money', 'qty')]
        textw = avail - 26 * mm * len(num) - sum(22 * mm for c in cols if c['kind'] == 'date')
        texts = [c for c in cols if c['kind'] == 'text']
        for c in cols:
            widths.append(26 * mm if c['kind'] in ('money', 'qty') else 22 * mm if c['kind'] == 'date' else max(25 * mm, textw / max(1, len(texts))))
        t = Table(data, colWidths=widths, repeatRows=1)
        base = [('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('FONTSIZE', (0, 0), (-1, -1), 8), ('LINEBELOW', (0, 0), (-1, 0), 0.8, colors.black),
                ('VALIGN', (0, 0), (-1, -1), 'TOP'), ('TOPPADDING', (0, 0), (-1, -1), 2), ('BOTTOMPADDING', (0, 0), (-1, -1), 2)]
        for j, c in enumerate(cols):
            if c['kind'] in ('money', 'qty'): base.append(('ALIGN', (j, 0), (j, -1), 'RIGHT'))
        t.setStyle(TableStyle(base + styles))
        story.append(t)
        if rep.get('note'): story += [Spacer(1, 4 * mm), KeepTogether([Paragraph('<b>Note</b>', BODY), Paragraph(rep['note'].replace('\n', '<br/>'), BODY)])]
        if any(r.get('edited') or r.get('label_original') for r in rep['rows']):
            story += [Spacer(1, 3 * mm), Paragraph(f'{EDIT_MARK} Changed from the ledger figure or wording; see the schedule of edits.', SUB)]

    # sign-off
    story += [NextPageTemplate('portrait'), PageBreak(), Paragraph('Sign-off', H2),
              Paragraph(f'This pack covers {period}. It was produced from the MSB Ledger books of {co["name"]}; '
                        + ('figures differing from the ledger are listed in the schedule of edits.' if n_edits else 'all figures are as recorded in the ledger.'), BODY), Spacer(1, 14 * mm)]
    sig = [['Prepared by', meta.get('prepared_by') or '', 'Signature', '', 'Date', ''],
           ['Approved by', meta.get('approved_by') or '', 'Signature', '', 'Date', '']]
    st = Table(sig, colWidths=[24 * mm, 45 * mm, 20 * mm, 45 * mm, 12 * mm, 30 * mm], rowHeights=[16 * mm, 16 * mm])
    st.setStyle(TableStyle([('FONTSIZE', (0, 0), (-1, -1), 9), ('VALIGN', (0, 0), (-1, -1), 'BOTTOM'),
                            ('LINEBELOW', (3, 0), (3, -1), 0.6, colors.black), ('LINEBELOW', (5, 0), (5, -1), 0.6, colors.black)]))
    story.append(st)
    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------- Excel
def _sheet(ws, company, rep):
    """Write one report (auditpack's common shape) onto a worksheet."""
    from openpyxl.comments import Comment
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    yellow = PatternFill('solid', fgColor='FFF3BF'); head_fill = PatternFill('solid', fgColor='E9ECEF')
    thin = Side(style='thin'); bold = Font(bold=True)
    ws.cell(1, 1, rep['title']).font = Font(bold=True, size=13)
    ws.cell(2, 1, f'{company} · {rep["subtitle"]}').font = Font(italic=True, color='555555')
    r0 = 3
    for w in rep.get('warnings') or []:
        ws.cell(r0, 1, f'Warning: {w}').font = Font(bold=True, color='B42318'); r0 += 1
    cols = rep['columns']
    hr = r0 + 1
    for j, c in enumerate(cols, 1):
        cell = ws.cell(hr, j, c['label']); cell.font = bold; cell.fill = head_fill; cell.border = Border(bottom=thin)
        if c['kind'] in ('money', 'qty'): cell.alignment = Alignment(horizontal='right')
    rr = hr
    for r in rep['rows']:
        if r.get('hidden'): continue
        rr += 1
        if r['kind'] in ('heading', 'note'):
            ws.cell(rr, 1, r['label']).font = Font(bold=r['kind'] == 'heading', italic=r['kind'] == 'note'); continue
        for j, c in enumerate(cols, 1):
            if c['key'] == 'label': v = r['label']
            else:
                raw = r['cells'].get(c['key'])
                v = float(_dec(raw)) if c['kind'] in ('money', 'qty') and _dec(raw) is not None else (None if raw is None else raw)
            cell = ws.cell(rr, j, v)
            if c['kind'] == 'money' or (r.get('money') and c['kind'] == 'qty'): cell.number_format = '#,##0.00;(#,##0.00)'
            elif c['kind'] == 'qty': cell.number_format = '#,##0.####'
            if r['kind'] in ('total', 'grand'): cell.font = bold; cell.border = Border(top=thin, bottom=Side(style='double') if r['kind'] == 'grand' else None)
            if c['key'] in (r.get('edited') or {}):
                cell.fill = yellow
                cell.comment = Comment(f'Ledger figure: {_money(r["edited"][c["key"]])}. Changed in the audit pack; see Schedule of edits.', 'MSB Ledger')
            if c['key'] == 'label' and r.get('label_original'):
                cell.fill = yellow; cell.comment = Comment(f'Ledger wording: {r["label_original"]}', 'MSB Ledger')
    if rep.get('note'):
        ws.cell(rr + 2, 1, 'Note').font = bold; ws.cell(rr + 3, 1, rep['note'])
    for j, c in enumerate(cols, 1):
        ws.column_dimensions[get_column_letter(j)].width = 16 if c['kind'] in ('money', 'qty') else 14 if c['kind'] == 'date' else 48
    ws.freeze_panes = ws.cell(hr + 1, 1)
    for row in ws.iter_rows():                    # names people typed are text, never formulas
        for cell in row:
            if cell.data_type == 'f': cell.data_type = 's'


def report_xlsx(company, rep):
    """One report as a workbook of its own."""
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = rep['title'][:31]
    _sheet(ws, company, rep)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def xlsx(meta, co, reps):
    from openpyxl import Workbook
    from openpyxl.styles import Font
    wb = Workbook()
    cover = wb.active; cover.title = 'Cover'
    final = meta['status'] == 'final'
    rows = [(co['name'], True), (meta['title'], True), (f'Period: {_date(meta["date_from"])} to {_date(meta["date_to"])}', False),
            (f'Status: {"FINAL" if final else "DRAFT (not yet final)"}' + (f', finalised by {meta.get("finalized_by_name")}' if final else ''), False),
            (f'Prepared by: {meta.get("prepared_by") or ""}', False), (f'Approved by: {meta.get("approved_by") or ""}', False),
            ('Yellow cells differ from the ledger; their comment shows the ledger figure and the reason. See the "Schedule of edits" sheet.', False)]
    for i, (v, bold) in enumerate(rows, 1):
        cover.cell(i, 1, v).font = Font(bold=bold, size=14 if i == 1 else 11)
    if meta.get('cover_note'): cover.cell(len(rows) + 2, 1, 'Notes').font = Font(bold=True); cover.cell(len(rows) + 3, 1, meta['cover_note'])
    cover.column_dimensions['A'].width = 100
    used = set()
    for rep in reps:
        name = rep['title'][:28].replace(':', '').replace('/', '-').replace('?', '').replace('*', '').replace('[', '').replace(']', '')
        while name in used: name = name[:26] + '_'
        used.add(name)
        _sheet(wb.create_sheet(name), co['name'], rep)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()
