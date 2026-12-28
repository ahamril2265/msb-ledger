"""Letterheads and print templates: how printed reports, documents and till receipts look.

A template only describes appearance (paper, columns, wording, where boxes sit). It holds no figures: those always come from the
ledger when something is printed. Everything here is checked against a fixed list of choices, because it ends up in other people's pages."""
import base64, binascii, io, re
from typing import Annotated, Literal, Optional
import pydantic
from db import Rule

REPORTS = ['profit-loss', 'balance-sheet', 'trial-balance', 'ageing', 'ageing-ap', 'sales-by-item', 'sales-by-customer', 'stock-value',
           'stock-by-location', 'customer-statement', 'supplier-statement', 'pos-shifts']
DOCUMENTS = ['QT', 'SO', 'DO', 'IV', 'CS', 'CN', 'DN', 'OR', 'PO', 'GR', 'PI', 'PV', 'JE', 'TR', 'AJ', 'ST', 'TI', 'OB']
KINDS = {*REPORTS, *DOCUMENTS, 'RECEIPT'}
MAX_LOGO = 300_000            # bytes; the screen shrinks a picture to well below this before sending it
MAX_TEMPLATES = 200           # per company


class Strict(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra='forbid', allow_inf_nan=False)


Text = lambda most: Annotated[str, pydantic.StringConstraints(max_length=most)]
Colour = Annotated[str, pydantic.StringConstraints(pattern=r'^#[0-9a-fA-F]{6}$')]
Mm = lambda lo, hi: Annotated[float, pydantic.Field(ge=lo, le=hi)]


class Box(Strict):
    """One thing placed on the page, in millimetres from the top left of its area."""
    id: Annotated[str, pydantic.StringConstraints(pattern=r'^[A-Za-z0-9_-]{1,40}$')]
    type: Literal['text', 'logo', 'line', 'rect']
    x: Mm(0, 420)
    y: Mm(0, 420)
    w: Mm(0, 420)
    h: Mm(0, 420)
    text: Text(2000) = ''
    size: Mm(5, 72) = 9
    bold: bool = False
    italic: bool = False
    align: Literal['left', 'center', 'right'] = 'left'
    color: Colour = '#000000'
    thick: Mm(0.1, 5) = 0.3


class Band(Strict):
    height: Mm(0, 260)
    boxes: Annotated[list[Box], pydantic.Field(max_length=80)]


class Column(Strict):
    key: Annotated[str, pydantic.StringConstraints(pattern=r'^[A-Za-z0-9_:-]{1,60}$')]
    label: Optional[Text(60)] = None                # none = the usual heading
    show: bool = True
    w: Optional[Mm(5, 200)] = None                  # none = automatic


class Design(Strict):
    paper: Literal['A4', 'A5', 'Letter', '80mm', '58mm'] = 'A4'
    orientation: Literal['portrait', 'landscape'] = 'portrait'
    margin: Mm(0, 40) = 15
    font: Literal['sans', 'serif', 'mono'] = 'sans'
    size: Mm(6, 16) = 9
    color: Colour = '#1f4e79'
    table: Literal['lines', 'grid', 'striped', 'plain'] = 'lines'
    title: Text(120) = ''
    letterhead: bool = True
    hide_zero: bool = False
    extra: bool = True                              # the second table, such as an invoice's payment history
    notes: Text(2000) = ''
    signatures: Annotated[list[Text(60)], pydantic.Field(max_length=4)] = []
    page_numbers: bool = True
    printed_at: bool = False
    columns: Annotated[list[Column], pydantic.Field(max_length=60)] = []
    header: Optional[Band] = None                   # none = arranged automatically; otherwise placed by hand in the designer
    footer: Optional[Band] = None


class TemplateIn(Strict):
    kind: str
    name: Text(60)
    design: Design
    is_default: bool = False


class DefaultIn(Strict):
    kind: str
    id: Optional[int] = None                        # none = the built-in Standard look


class Letterhead(Strict):
    logo: Optional[Text(MAX_LOGO * 4 // 3 + 100)] = None
    logo_height: Mm(6, 40) = 16
    align: Literal['left', 'center', 'right'] = 'left'
    tagline: Text(120) = ''
    show_address: bool = True
    show_reg_no: bool = True
    show_tax_no: bool = False
    show_phone: bool = True
    show_email: bool = True
    show_website: bool = False
    footer: Text(300) = ''
    receipt_logo: bool = True
    receipt_message: Text(200) = 'Thank you! Please come again.'


def check(t: TemplateIn):
    if t.kind not in KINDS: raise Rule('There is no such report or document.')
    if not t.name.strip(): raise Rule('Give the template a name.')
    if t.name.strip().lower() == 'standard': raise Rule('"Standard" is the built-in look. Choose another name.')
    roll = t.design.paper in ('80mm', '58mm')
    if roll != (t.kind == 'RECEIPT'): raise Rule('Till receipts use 80 mm or 58 mm paper; everything else uses A4, A5 or Letter.')
    if len({c.key for c in t.design.columns}) != len(t.design.columns): raise Rule('A column is listed twice.')
    for band in (t.design.header, t.design.footer):
        if band and len({b.id for b in band.boxes}) != len(band.boxes): raise Rule('Two boxes have the same id.')


def check_logo(url):
    """Only a real, reasonably sized PNG or JPEG. Other formats (SVG can carry scripts) are refused."""
    if not url: return None
    m = re.fullmatch(r'data:image/(png|jpeg);base64,([A-Za-z0-9+/]+={0,2})', url)
    if not m: raise Rule('The logo must be a PNG or JPEG picture.')
    try: raw = base64.b64decode(m[2], validate=True)
    except (binascii.Error, ValueError): raise Rule('The logo file is damaged.')
    if len(raw) > MAX_LOGO: raise Rule('The logo is too large. Use a picture under 300 KB.')
    try:
        img = picture(raw)
        if max(img.size) > 3000: raise Rule('The logo is too large. Use a picture at most 3000 pixels wide or high.')
        if img.format != {'png': 'PNG', 'jpeg': 'JPEG'}[m[1]]: raise ValueError
        img.load()
    except Rule: raise
    except Exception: raise Rule('The logo file is damaged or is not a PNG or JPEG picture.')
    return url


def picture(raw):
    from PIL import Image
    return Image.open(io.BytesIO(raw), formats=['PNG', 'JPEG'])


def logo_bytes(url):
    return base64.b64decode(url.split(',', 1)[1]) if url else None
