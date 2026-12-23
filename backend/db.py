import os, time
import envfile  # noqa: F401  (reads ../.env before any setting below is used)
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
import certifi, psycopg
from psycopg.conninfo import conninfo_to_dict
from psycopg.rows import dict_row

# Neon (and Vercel's Neon integration) provide DATABASE_URL; locally the project's own PostgreSQL on port 5434 is used.
DSN = os.environ.get('DATABASE_URL') or os.environ.get('MSB_DSN', 'host=localhost port=5434 dbname=msbledger user=msb')


def tls(dsn):
    """A database anywhere but this PC must prove who it is (certificate and host name), whatever the connection string says."""
    d = conninfo_to_dict(dsn); hosts = (d.get('host') or d.get('hostaddr') or os.environ.get('PGHOST') or 'localhost').split(',')
    if all(h in ('localhost', '127.0.0.1', '::1') or h.startswith('/') for h in hosts): return {}
    return {'sslmode': 'verify-full', 'sslrootcert': d.get('sslrootcert') or certifi.where()}


TLS = tls(DSN)

# Business dates are Brunei dates. Servers (Vercel, Neon) run on UTC, so set the zone for Python and for every
# database session; otherwise a sale at 7am in Brunei would be dated the day before.
APP_TZ = os.environ.get('MSB_TIMEZONE', 'Asia/Brunei')
os.environ['TZ'] = APP_TZ
if hasattr(time, 'tzset'):
    time.tzset()


@contextmanager
def tx():
    """One transaction: commits on success, rolls back on any error."""
    with psycopg.connect(DSN, row_factory=dict_row, **TLS) as con:
        with con.cursor() as cur:
            cur.execute("SELECT set_config('TimeZone', %s, false)", (APP_TZ,))
            yield cur


def one(cur, sql, *args):
    cur.execute(sql, args)
    return cur.fetchone()


def all_(cur, sql, *args):
    cur.execute(sql, args)
    return cur.fetchall()


def D(v) -> Decimal:
    try: n = Decimal(str(v or 0))
    except InvalidOperation: raise Rule('One of the amounts is not a number.')
    if not n.is_finite(): raise Rule('One of the amounts is not a number.')       # NaN and Infinity would slip past every "more than" check
    return n


def r2(v) -> Decimal:
    return D(v).quantize(Decimal('0.01'))


class Rule(Exception):
    """A business-rule violation shown to the user (HTTP 400)."""
