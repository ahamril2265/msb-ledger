"""Starter charts of accounts for the New Company Setup wizard.

Every chart includes the accounts the posting engine relies on (the ones with a 'special' tag), so a new company
can post every document type from day one. Industries add accounts on top of the common core."""

# code, name, type, special   (special = the role the posting engine looks the account up by)
CORE = [
    ('1000', 'Cash in Hand', 'asset', 'CASH'), ('1010', 'Bank - Current Account', 'asset', 'BANK'),
    ('1100', 'Trade Debtors (control)', 'asset', 'AR_CONTROL'), ('1200', 'Stock', 'asset', 'STOCK'),
    ('2100', 'Trade Creditors (control)', 'liability', 'AP_CONTROL'), ('2150', 'Goods Received Not Invoiced', 'liability', 'GRNI'),
    ('3000', 'Share Capital', 'equity', None), ('3100', 'Retained Earnings', 'equity', 'RETAINED'),
    ('3900', 'Opening Balance Suspense', 'equity', 'OB_SUSPENSE'),
    ('4000', 'Sales', 'income', 'SALES'), ('4010', 'Sales Returns', 'income', 'SALES_RETURN'),
    ('5000', 'Cost of Goods Sold', 'cogs', 'COGS'), ('5010', 'Purchases (non-stock)', 'cogs', 'PURCHASES'),
    ('5020', 'Stock Adjustments', 'cogs', 'STOCK_ADJ'),
]

COMMON = [
    ('1020', 'Bank - Savings Account', 'asset', None), ('1300', 'Deposits & Prepayments', 'asset', None),
    ('1510', 'Office Equipment', 'asset', None), ('1590', 'Accumulated Depreciation', 'asset', None),
    ('2200', 'Accruals', 'liability', None), ('2300', 'Director Loan', 'liability', None),
    ('4100', 'Other Income', 'income', None),
    ('6000', 'Rent', 'expense', None), ('6010', 'Salaries & Wages', 'expense', None), ('6015', 'TAP & SCP Contributions', 'expense', None),
    ('6020', 'Electricity & Water', 'expense', None), ('6025', 'Telephone & Internet', 'expense', None),
    ('6040', 'Bank Charges', 'expense', None), ('6050', 'Office Supplies', 'expense', None),
    ('6060', 'Repairs & Maintenance', 'expense', None), ('6070', 'Professional Fees', 'expense', None),
    ('6080', 'Depreciation', 'expense', None), ('6090', 'General Expenses', 'expense', None),
]

INDUSTRY = {
    'retail': ('Retail company', 'Shops and supermarkets selling to the public, usually through a till.', [
        ('1030', 'Card & E-wallet Clearing', 'asset', None), ('1040', 'Till Float', 'asset', None),
        ('4020', 'Discounts Given', 'income', None), ('5030', 'Stock Shrinkage & Breakage', 'cogs', None),
        ('6100', 'Card & E-wallet Charges', 'expense', None), ('6110', 'Shop Supplies & Packaging', 'expense', None),
        ('6120', 'Advertising & Promotions', 'expense', None),
    ]),
    'distribution': ('Distribution company', 'Wholesalers and distributors buying in bulk and selling on credit to shops.', [
        ('1500', 'Motor Vehicles', 'asset', None), ('2500', 'Hire Purchase - Vehicles', 'liability', None),
        ('4030', 'Delivery Charges Recovered', 'income', None), ('5040', 'Freight & Import Duty', 'cogs', None),
        ('6030', 'Transport & Fuel', 'expense', None), ('6130', 'Vehicle Maintenance', 'expense', None),
        ('6140', 'Warehouse Rent', 'expense', None), ('6150', 'Sales Commission', 'expense', None),
        ('6160', 'Bad Debts', 'expense', None),
    ]),
    'service': ('Service company', 'Businesses selling time and expertise, such as consultants, repairers or agencies.', [
        ('1150', 'Unbilled Work', 'asset', None), ('2250', 'Customer Deposits', 'liability', None),
        ('4040', 'Service Fees', 'income', None), ('4050', 'Maintenance Contracts', 'income', None),
        ('5050', 'Subcontractor Costs', 'cogs', None),
        ('6170', 'Travel', 'expense', None), ('6180', 'Training', 'expense', None), ('6190', 'Software Subscriptions', 'expense', None),
    ]),
    'manufacturing': ('Manufacturing company', 'Businesses turning raw materials into finished goods.', [
        ('1210', 'Raw Materials', 'asset', None), ('1220', 'Work in Progress', 'asset', None),
        ('1520', 'Plant & Machinery', 'asset', None),
        ('5060', 'Direct Labour', 'cogs', None), ('5070', 'Factory Overheads', 'cogs', None), ('5080', 'Packing Materials', 'cogs', None),
        ('6200', 'Factory Rent', 'expense', None), ('6210', 'Machine Maintenance', 'expense', None),
    ]),
    'construction': ('Construction company', 'Contractors working on projects with progress claims and retention.', [
        ('1160', 'Retention Receivable', 'asset', None), ('1520', 'Plant & Machinery', 'asset', None),
        ('2260', 'Retention Payable', 'liability', None),
        ('4060', 'Contract Revenue', 'income', None), ('4070', 'Variation Orders', 'income', None),
        ('5090', 'Site Materials', 'cogs', None), ('5100', 'Subcontractors', 'cogs', None), ('5110', 'Site Labour', 'cogs', None),
        ('6220', 'Equipment Hire', 'expense', None), ('6230', 'Site Insurance', 'expense', None),
    ]),
}

METHODS = {
    'industry': 'Simplified chart for your type of business',
    'copy': 'Copy the chart of accounts from an existing company',
    'build': 'Build your own (start with only the essential accounts)',
}


def chart(industry):
    """The full starter chart for an industry, sorted by code."""
    extra = INDUSTRY[industry][2] if industry in INDUSTRY else []
    rows = {c[0]: c for c in CORE + COMMON + extra}
    return sorted(rows.values(), key=lambda r: r[0])


def templates():
    return [{'key': k, 'name': v[0], 'about': v[1],
             'accounts': [{'code': c, 'name': n, 'type': t, 'essential': s is not None} for c, n, t, s in chart(k)]}
            for k, v in INDUSTRY.items()]
