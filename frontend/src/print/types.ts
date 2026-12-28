/** Print templates: what a template can say, and the shape every report, document and receipt is turned into before printing.
 *  The server checks templates against the same choices (backend/printing.py). */
export type BoxType = 'text' | 'logo' | 'line' | 'rect'
export interface Box { id: string; type: BoxType; x: number; y: number; w: number; h: number; text: string; size: number; bold: boolean; italic: boolean
  align: 'left' | 'center' | 'right'; color: string; thick: number }
export interface Band { height: number; boxes: Box[] }
export interface ColumnChoice { key: string; label: string | null; show: boolean; w: number | null }
export interface Design {
  paper: 'A4' | 'A5' | 'Letter' | '80mm' | '58mm'; orientation: 'portrait' | 'landscape'; margin: number
  font: 'sans' | 'serif' | 'mono'; size: number; color: string; table: 'lines' | 'grid' | 'striped' | 'plain'
  title: string; letterhead: boolean; hide_zero: boolean; extra: boolean; notes: string; signatures: string[]
  page_numbers: boolean; printed_at: boolean; columns: ColumnChoice[]
  header: Band | null; footer: Band | null            // null = arranged automatically
}
export interface Template { id: number; kind: string; name: string; is_default: boolean; design: Design; updated_at: string }
export interface Letterhead { logo: string | null; logo_height: number; align: 'left' | 'center' | 'right'; tagline: string; show_address: boolean; show_reg_no: boolean
  show_tax_no: boolean; show_phone: boolean; show_email: boolean; show_website: boolean; footer: string; receipt_logo: boolean; receipt_message: string }
export interface CompanyInfo { name: string; reg_no?: string | null; tax_no?: string | null; address1?: string | null; address2?: string | null; city?: string | null; district?: string | null
  postcode?: string | null; country?: string | null; phone?: string | null; email?: string | null; website?: string | null; currency_symbol: string }
export interface PrintSetup { company: CompanyInfo; letterhead: Letterhead; templates: Template[]; can_edit: boolean }

export interface Col { key: string; label: string; kind: 'text' | 'num' | 'date'; w?: number   // usual width in mm; none = takes what is left
  group?: string            // columns that are chosen together, such as one per stock location
  off?: boolean             // not shown unless a template asks for it
  tell?: boolean }          // leaving it out is mentioned on the page
export interface Row { kind: 'line' | 'heading' | 'total' | 'grand'; cells: Record<string, string>; zero?: boolean      // zero: a line without any amount
  tag?: boolean }                                                    // a line that carries a caption, such as a balance brought forward
export interface PrintTable { title?: string; columns: Col[]; rows: Row[]; empty?: string
  optional?: boolean }      // extra information, such as a payment history: printed last, and a template can leave it out
export interface PrintData {
  title: string; fields: Record<string, string>; tables: PrintTable[]
  remarks: string[]         // always printed: warnings and checks that belong to the figures
  stamp?: string            // DRAFT, CANCELLED, SAMPLE: printed across the page
  sums?: string             // the totals under the table, one per line
}

export const PAPER: Record<Design['paper'], [number, number]> = { A4: [210, 297], A5: [148, 210], Letter: [215.9, 279.4], '80mm': [80, 0], '58mm': [58, 0] }     // 0 = as long as needed
export const PX = 96 / 25.4          // CSS pixels in a millimetre

export type Group = 'Reports' | 'Sales documents' | 'Purchase documents' | 'Other documents' | 'Till'
export const KINDS: { key: string; label: string; group: Group }[] = [
  { key: 'profit-loss', label: 'Profit & loss', group: 'Reports' }, { key: 'balance-sheet', label: 'Balance sheet', group: 'Reports' }, { key: 'trial-balance', label: 'Trial balance', group: 'Reports' },
  { key: 'ageing', label: 'Who owes us (debtor ageing)', group: 'Reports' }, { key: 'ageing-ap', label: 'What we owe (creditor ageing)', group: 'Reports' },
  { key: 'sales-by-item', label: 'Sales & profit by item', group: 'Reports' }, { key: 'sales-by-customer', label: 'Sales by customer', group: 'Reports' },
  { key: 'stock-value', label: 'Stock value', group: 'Reports' }, { key: 'stock-by-location', label: 'Stock by location', group: 'Reports' },
  { key: 'customer-statement', label: 'Customer statement', group: 'Reports' }, { key: 'supplier-statement', label: 'Supplier statement', group: 'Reports' }, { key: 'pos-shifts', label: 'POS shifts & cash counts', group: 'Reports' },
  { key: 'QT', label: 'Quotation', group: 'Sales documents' }, { key: 'SO', label: 'Sales order', group: 'Sales documents' }, { key: 'DO', label: 'Delivery order', group: 'Sales documents' },
  { key: 'IV', label: 'Invoice', group: 'Sales documents' }, { key: 'CS', label: 'Cash sale (office)', group: 'Sales documents' }, { key: 'OR', label: 'Customer receipt', group: 'Sales documents' },
  { key: 'CN', label: 'Credit note', group: 'Sales documents' }, { key: 'DN', label: 'Debit note', group: 'Sales documents' },
  { key: 'PO', label: 'Purchase order', group: 'Purchase documents' }, { key: 'GR', label: 'Goods received', group: 'Purchase documents' }, { key: 'PI', label: 'Purchase invoice', group: 'Purchase documents' },
  { key: 'PV', label: 'Supplier payment', group: 'Purchase documents' },
  { key: 'JE', label: 'Journal entry', group: 'Other documents' }, { key: 'TR', label: 'Bank transfer', group: 'Other documents' }, { key: 'AJ', label: 'Stock adjustment', group: 'Other documents' },
  { key: 'ST', label: 'Stock transfer', group: 'Other documents' }, { key: 'TI', label: 'Stock in from sister company', group: 'Other documents' }, { key: 'OB', label: 'Opening balance', group: 'Other documents' },
  { key: 'RECEIPT', label: 'Till receipt', group: 'Till' },
]
export const kindLabel = (k: string) => KINDS.find(x => x.key === k)?.label ?? k
export const isReport = (k: string) => k.includes('-') || k === 'ageing'

/** Reports that need the width print sideways unless a template says otherwise. */
const WIDE = new Set(['customer-statement', 'supplier-statement', 'pos-shifts', 'stock-by-location'])
export function standard(kind: string): Design {
  const d: Design = { paper: 'A4', orientation: WIDE.has(kind) ? 'landscape' : 'portrait', margin: 15, font: 'sans', size: 9, color: '#1f4e79', table: 'lines', title: '', letterhead: true,
    hide_zero: false, extra: true, notes: '', signatures: [], page_numbers: true, printed_at: isReport(kind), columns: [], header: null, footer: null }
  if (kind === 'RECEIPT') return { ...d, paper: '80mm', margin: 4, font: 'mono', size: 8, color: '#000000', table: 'plain', page_numbers: false }
  if (['DO', 'GR', 'ST'].includes(kind)) return { ...d, signatures: ['Delivered by', 'Received by'] }
  return d
}
