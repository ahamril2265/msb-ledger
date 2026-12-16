"""Create the schema, companies and demo users, then import from the old systems.
usage: python setup_db.py [--reset]"""
import os, sys
import bcrypt
from db import tx, one
import importer

USERS = [  # username, full name, role  (demo password for everyone: see DEMO_PASSWORD)
    ('owner', 'Business Owner', 'admin'),
    ('books', 'Bookkeeper', 'bookkeeper'),
    ('counter', 'Counter Sales', 'sales'),
    ('store', 'Storekeeper', 'store'),
    ('ali', 'Ali (Field Sales)', 'field_sales'),
    ('siti', 'Siti (Field Sales)', 'field_sales'),
    ('till1', 'Nur (Cashier)', 'cashier'),
]
DEMO_PASSWORD = os.environ.get('MSB_DEMO_PASSWORD', 'demo123')


def main(reset):
    with tx() as cur:
        if reset:
            cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        if not one(cur, "SELECT to_regclass('company') t")['t']:
            cur.execute(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
        cur.execute(open(os.path.join(os.path.dirname(__file__), 'migrations.sql')).read())
        for code, name in [('ROCKWIN', 'Rockwin Sdn Bhd'), ('MUSTAWA', 'Mustawa Sdn Bhd')]:
            cur.execute("INSERT INTO company(code,name) VALUES (%s,%s) ON CONFLICT (code) DO NOTHING", (code, name))
        h = bcrypt.hashpw(DEMO_PASSWORD.encode(), bcrypt.gensalt()).decode()
        for u, n, r in USERS:
            cur.execute("INSERT INTO app_user(username,full_name,role,password_hash) VALUES (%s,%s,%s,%s) ON CONFLICT (username) DO NOTHING", (u, n, r, h))
    for code in ('ROCKWIN', 'MUSTAWA'):
        with tx() as cur:
            print(code, dict(importer.run(cur, code)))


if __name__ == '__main__':
    main('--reset' in sys.argv)
