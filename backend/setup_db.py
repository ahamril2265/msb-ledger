"""Create the schema, companies and demo users, then import from the old systems.
usage: python setup_db.py [--reset]"""
import os, sys
from db import tx, one
import importer
from passwords import new_password, hash_password

USERS = [  # username, full name, role  (each gets its own random password, printed once at the end)
    ('owner', 'Business Owner', 'admin'),
    ('books', 'Bookkeeper', 'bookkeeper'),
    ('counter', 'Counter Sales', 'sales'),
    ('store', 'Storekeeper', 'store'),
    ('ali', 'Ali (Field Sales)', 'field_sales'),
    ('siti', 'Siti (Field Sales)', 'field_sales'),
    ('till1', 'Nur (Cashier)', 'cashier'),
]


def main(reset):
    made = []
    with tx() as cur:
        if reset:
            cur.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        if not one(cur, "SELECT to_regclass('company') t")['t']:
            cur.execute(open(os.path.join(os.path.dirname(__file__), 'schema.sql')).read())
        cur.execute(open(os.path.join(os.path.dirname(__file__), 'migrations.sql')).read())
        for code, name in [('ROCKWIN', 'Rockwin Sdn Bhd'), ('MUSTAWA', 'Mustawa Sdn Bhd')]:
            cur.execute("INSERT INTO company(code,name) VALUES (%s,%s) ON CONFLICT (code) DO NOTHING", (code, name))
        for u, n, r in USERS:
            pw = new_password()
            if one(cur, "INSERT INTO app_user(username,full_name,role,password_hash,must_change,password_expires) VALUES (%s,%s,%s,%s,true,now() + interval '24 hours') ON CONFLICT (username) DO NOTHING RETURNING id",
                   u, n, r, hash_password(pw)):
                made.append((u, pw))
    for code in ('ROCKWIN', 'MUSTAWA'):
        with tx() as cur:
            print(code, dict(importer.run(cur, code)))
    if made:
        print('\nLogins created. Write these down: the passwords are not shown again.')
        for u, pw in made: print(f'  {u:10} {pw}')


if __name__ == '__main__':
    main('--reset' in sys.argv)
