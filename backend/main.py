"""MSB Ledger API.  Run:  uvicorn main:app --port 8040"""
import datetime, hashlib, hmac, os, re, secrets, sys, time
# make the sibling modules (db, engine, ...) importable however the app is loaded: `uvicorn main:app` from backend/,
# or `backend.main:app` from the project root as Vercel does
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from decimal import Decimal
from typing import Annotated, Optional
from urllib.parse import urlsplit
import envfile  # noqa: F401  (reads ../.env first)
from fastapi import FastAPI, Depends, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, FileResponse, Response
from fastapi.staticfiles import StaticFiles
import psycopg, pydantic
from typing_extensions import TypedDict
from db import tx, one, all_, D, r2, Rule
import engine, importer, mfa, reports
import migrate, passwords, printing
from passwords import RETIRED, new_password, hash_password


def _pc_secret():
    """On a PC without MSB_SECRET: a random one of its own, made at the first start and kept in data/ (never in git or on Vercel)."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data', 'local_secret.key')
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'x') as f: f.write(secrets.token_urlsafe(48))
    except FileExistsError: pass
    except OSError: return ''
    for _ in range(20):                      # another process may be writing it this very moment
        with open(path) as f: s = f.read().strip()
        if s: return s
        time.sleep(0.05)
    return ''


def settings_problems(secret, vercel, database_url):
    """What must be fixed before the app may serve anything (shown on every page; names only, never values)."""
    out = []
    if not secret: out.append('MSB_SECRET is missing. Set it to a long random string.')
    elif len(secret) < 32 or len(set(secret)) < 10 or 'change-me' in secret:
        out.append('MSB_SECRET is too easy to guess. Use at least 32 random characters. Changing it signs everyone out, and two-step sign-in has to be '
                   'set up again: on the office PC run "python set_password.py --reset-mfa <username>" for each owner.')
    if vercel and not database_url: out.append('DATABASE_URL is missing.')         # never a database on localhost there
    return out


_VERCEL = bool(os.environ.get('VERCEL'))
SECRET = os.environ.get('MSB_SECRET') or ('' if _VERCEL else _pc_secret())
PROBLEMS = settings_problems(SECRET, _VERCEL, os.environ.get('DATABASE_URL'))
app = FastAPI(title='MSB Ledger', docs_url=None, redoc_url=None, openapi_url=None)      # no public list of every endpoint and field

if PROBLEMS:
    from fastapi.responses import PlainTextResponse

    @app.middleware('http')
    async def missing_settings(request, call_next):
        return PlainTextResponse('MSB Ledger is not configured yet.\n\n- ' + '\n- '.join(PROBLEMS) + '\n\nOn Vercel: Settings > Environment Variables (tick Production), then redeploy. '
                                 'On a PC: the .env file.\n', status_code=500)


class BaseModel(pydantic.BaseModel):
    """What a request may contain. Numbers must be real numbers: NaN and Infinity are refused everywhere."""
    model_config = pydantic.ConfigDict(allow_inf_nan=False)


Number = Annotated[float, pydantic.AllowInfNan(False)]


ROLES = {
    'admin': {'*'},
    'bookkeeper': {'*'},
    'sales': {'sales', 'customers', 'stock_view', 'receipts', 'reports_sales'},
    'store': {'stock', 'stock_view', 'purchases', 'delivery', 'reports_stock'},
    'field_sales': {'requests', 'stock_view', 'customers_view'},
    'cashier': {'pos', 'stock_view', 'customers_view'},
}
SEES_COST = {'admin', 'bookkeeper', 'store'}
POS_COMPANY = os.environ.get('MSB_POS_COMPANY', 'MUSTAWA')   # the till runs for this company only
DOC_PERM = {'QT': 'sales', 'SO': 'sales', 'DO': 'delivery', 'IV': 'sales', 'CS': 'sales', 'CN': 'sales', 'DN': 'sales',
            'OR': 'receipts', 'PO': 'purchases', 'GR': 'purchases', 'PI': 'accounting', 'PV': 'accounting', 'JE': 'accounting',
            'TR': 'accounting', 'AJ': 'stock', 'OB': 'accounting', 'TI': 'accounting', 'ST': 'stock'}
CONVERT = {'QT': ['SO', 'IV'], 'SO': ['DO', 'IV'], 'DO': ['IV'], 'PO': ['GR', 'PI'], 'GR': ['PI']}


@app.exception_handler(Rule)
async def rule_error(_, e: Rule):
    return JSONResponse({'detail': str(e)}, status_code=400)


@app.exception_handler(RequestValidationError)
async def input_error(_, e):
    """What was wrong and where, but never the value itself: it may be a password, and NaN can't be sent back."""
    return JSONResponse({'detail': [{k: x[k] for k in ('type', 'loc', 'msg')} for x in e.errors()]}, status_code=422)


@app.exception_handler(psycopg.DataError)
async def value_error(_, e):
    """A value the database can't hold, for example a number with thirty digits."""
    return JSONResponse({'detail': 'One of the values is not valid.'}, status_code=400)


# ---------------- browser protection headers ----------------
# Scripts, styles, images and API calls only from this site; no other site may show these pages in a frame (clickjacking);
# browsers must not guess file types. 'unsafe-inline' for styles only: the UI library sets inline style attributes.
SECURITY_HEADERS = {
    'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                               "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
    'X-Frame-Options': 'DENY',
    'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'strict-origin-when-cross-origin',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=(), payment=()',
    'Cross-Origin-Opener-Policy': 'same-origin',
}


@app.middleware('http')
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    for k, v in SECURITY_HEADERS.items():
        response.headers.setdefault(k, v)
    if request.url.path.startswith(('/api/', '/assets/')):
        response.headers.setdefault('Cache-Control', 'no-store')        # business data (and "no such file") never sits in a browser or proxy cache
    return response


# ---------------- requests from other sites ----------------
@app.middleware('http')
async def same_site_only(request: Request, call_next):
    """The sign-in is a cookie, which browsers attach by themselves, so every change must provably come from our own pages:
    they send X-Client (another site cannot add a header without permission, which this server never gives), and the Origin
    must be this site. The cookie is SameSite=Strict as well."""
    if request.method not in ('GET', 'HEAD', 'OPTIONS') and request.url.path.startswith('/api/'):
        h = request.headers
        origin = h.get('origin')
        ours = {h.get('host'), h.get('x-forwarded-host')} - {None}
        if not h.get('x-client') or (origin and urlsplit(origin).netloc not in ours):
            return JSONResponse({'detail': 'This request did not come from MSB Ledger. Reload the page and try again.'}, status_code=403)
    return await call_next(request)


# ---------------- stale browser copies ----------------
@app.middleware('http')
async def clear_stale_copies(request: Request, call_next):
    """Early versions of the page were sent without cache rules, so some browsers kept them for months. Current pages send
    X-Client on every API call; a call without it comes from such an old copy, so tell that browser to drop its cache."""
    response = await call_next(request)
    if request.url.path.startswith('/api/') and not request.headers.get('x-client'):
        response.headers['Clear-Site-Data'] = '"cache"'
    return response


# ---------------- schema upgrades ----------------
_SCHEMA_OK = False


def ensure_schema():
    """Once per server process: a deployed database (e.g. Neon) picks up new columns by itself. With the limited database
    login the app can't do that, so it says what to run (migrate.py)."""
    global _SCHEMA_OK
    if _SCHEMA_OK: return
    try:
        with tx() as cur: migrate.ensure(cur)
    except migrate.OutOfDate:
        raise HTTPException(503, 'The database needs an update first. On the office PC run: python migrate.py (see DEPLOY.md).')
    _SCHEMA_OK = True


# ---------------- limits & system record ----------------
LIMITS = True


def limit(what, who, most, minutes):
    """At most so many requests per person or address in a time window. Counted in the database, so it holds across server instances."""
    if not LIMITS: return
    with tx() as cur:                      # its own transaction: the count stays even when the request is refused
        r = one(cur, """INSERT INTO rate_limit AS r (key, started, n) VALUES (%s, now(), 1) ON CONFLICT (key) DO UPDATE SET
                          n = CASE WHEN r.started < now() - make_interval(mins => %s) THEN 1 ELSE r.n + 1 END,
                          started = CASE WHEN r.started < now() - make_interval(mins => %s) THEN now() ELSE r.started END
                        RETURNING n, extract(epoch FROM started + make_interval(mins => %s) - now())::float AS rest""", f'{what}:{who}', minutes, minutes, minutes)
        if r['n'] == 1: cur.execute("DELETE FROM rate_limit WHERE started < now() - interval '1 day'")
    if r['n'] > most: raise HTTPException(429, f"Too many requests. Wait {_wait_text(max(1, int(-(-r['rest'] // 1))))} and try again.")


def visitor(request: Request):
    """Pages anyone can ask for before signing in."""
    ensure_schema()
    limit('visitor', client_ip(request), 120, 1)


async def _upload(request: Request, most=100_000_000):
    """The body of an uploaded backup, refused as soon as it is too big."""
    import json
    parts, size = [], 0
    async for part in request.stream():
        size += len(part)
        if size > most: raise HTTPException(413, 'This file is too big for a backup.')
        parts.append(part)
    try:
        return json.loads(b''.join(parts))
    except ValueError:
        raise Rule('This is not an MSB Ledger backup file.')


def system_log(cur, request: Request, username, action, detail=None):
    import json
    cur.execute("INSERT INTO system_log(username, ip, action, detail) VALUES (%s,%s,%s,%s)", (username, client_ip(request), action, json.dumps(detail or {}, default=str)))


# ---------------- auth & context ----------------
class Ctx:
    def __init__(self, user, company_id, sid=None, mfa_on=False, confirmed=False, must_change=False, mfa_waived=False):
        self.user, self.cid = user, company_id
        self.sid = sid                                    # this session's row in user_session
        self.mfa_waived = mfa_waived
        self.mfa_on, self.confirmed = mfa_on, confirmed   # confirmed: gave the password and a code in the last few minutes
        self.must_change = must_change                    # signed in with a temporary (or too weak) password: may only choose a new one
        self.role = user['role']
        self.boss = user.pop('owner_id', None) or user['id']    # whose companies this login works in: a staff login's owner, or the owner themselves

    def can(self, perm):
        p = ROLES[self.role]
        return '*' in p or perm in p

    def need(self, perm):
        if not self.can(perm):
            raise HTTPException(403, "You don't have permission for this.")


# A sign-in is a random id in a cookie the page's scripts can't read; the database keeps only its keyed hash. Ending a session
# is deleting its row, so signing out, a new password, a new role, switching a login off, a restore and a reset all work at once.
SESSION_HOURS = 12


def _sid(token):
    return hmac.new(SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()


def _portal(request: Request, asked=None):
    """Office, field sales and till each keep their own sign-in, so they can be open side by side in one browser."""
    p = asked or request.headers.get('x-portal')
    return p if p in PORTALS else 'admin'


def _cookie(request: Request, portal):
    https = bool(os.environ.get('VERCEL')) or request.url.scheme == 'https' or request.headers.get('x-forwarded-proto') == 'https'
    return ('__Host-' if https else '') + 'msb_' + portal, https


CONFIRM_MINUTES = 5


def start_session(cur, request: Request, response: Response, user_id, portal=None, confirmed=False):
    """A new session id on every sign-in, sent as an HttpOnly, SameSite=Strict (and on https, Secure) cookie."""
    token = secrets.token_urlsafe(32)
    cur.execute("DELETE FROM user_session WHERE expires_at < now()")
    cur.execute("INSERT INTO user_session(id, user_id, expires_at, confirmed_until) VALUES (%s,%s,now() + make_interval(hours => %s), CASE WHEN %s THEN now() + make_interval(mins => %s) END)",
                (_sid(token), user_id, SESSION_HOURS, confirmed, CONFIRM_MINUTES))
    name, https = _cookie(request, _portal(request, portal))
    response.set_cookie(name, token, max_age=SESSION_HOURS * 3600, path='/', secure=https, httponly=True, samesite='strict')
    _remember_device(cur, request, response, user_id)


def clear_cookie(request: Request, response: Response):
    name, https = _cookie(request, _portal(request))
    response.delete_cookie(name, path='/', secure=https, httponly=True, samesite='strict')


def end_sessions(cur, user_id):
    cur.execute("DELETE FROM user_session WHERE user_id=%s", (user_id,))


# Guessing is slowed down, not blocked for good: after 5 misses each further miss doubles the wait (30 seconds, 1 minute, 2, 4 ...
# up to 15 minutes). A browser that has signed in to a login before keeps its own count for it, so someone else guessing
# that login from elsewhere can't keep its real user out.
FREE_TRIES, FIRST_WAIT, LONGEST_WAIT, LOCK_IP = 5, 30, 900, 30
DEVICE_DAYS = 180


def _device(request: Request):
    """This browser's id as stored (hashed), or '' if it has none."""
    token = request.cookies.get(_cookie(request, 'device')[0])
    return _sid('device:' + token) if token else ''


def _remember_device(cur, request: Request, response: Response, user_id):
    name, https = _cookie(request, 'device')
    token = request.cookies.get(name) or ''
    if len(token) != 43: token = secrets.token_urlsafe(32)
    cur.execute("DELETE FROM known_device WHERE last_used < now() - make_interval(days => %s)", (DEVICE_DAYS,))
    cur.execute("INSERT INTO known_device(id, user_id) VALUES (%s,%s) ON CONFLICT (id, user_id) DO UPDATE SET last_used=now()", (_sid('device:' + token), user_id))
    response.set_cookie(name, token, max_age=DEVICE_DAYS * 86400, path='/', secure=https, httponly=True, samesite='strict')


def _wait_text(seconds):
    n, unit = (seconds, 'second') if seconds < 60 else (-(-seconds // 60), 'minute')
    return f'{n} {unit}{"s" if n != 1 else ""}'


def client_ip(request: Request):
    h = request.headers
    return (h.get('x-real-ip') or h.get('x-forwarded-for', '').split(',')[0].strip() or (request.client.host if request.client else '')) or None


class NeedCode(Exception):
    """The password was right; this login also needs a code from the authenticator app."""


def _use_code(cur, u, code):
    """Spend an authenticator code or a recovery code. Either works once."""
    step = mfa.match(mfa.secret(SECRET, u['mfa_nonce']), code, u['mfa_last_step'])
    if step:
        return bool(one(cur, "UPDATE app_user SET mfa_last_step=%s WHERE id=%s AND mfa_last_step < %s RETURNING id", step, u['id'], step))
    h = mfa.recovery_hash(code)
    if not one(cur, "UPDATE app_user SET mfa_recovery=array_remove(mfa_recovery, %s) WHERE id=%s AND %s = ANY(mfa_recovery) RETURNING id", h, u['id'], h): return False
    engine.audit(cur, None, u['id'], 'user', u['id'], 'mfa_recovery_used', {})
    return True


def verify_password(username, password, request: Request, code=None, ask_code=True):
    """Check a username and password (and the code, if the login has two-step sign-in), slowing down guesses (see FREE_TRIES).
    A wrong code counts as a miss. Returns the user, or raises 401/403/429, or NeedCode."""
    username, ip = username.strip().lower().replace('\0', '')[:100], client_ip(request)
    broken = need_code = bad_code = expired = ok = False
    with tx() as cur:
        # one try at a time per address and per login, so guesses sent at the same moment can't slip past the limit
        cur.execute("SELECT pg_advisory_xact_lock(724011, hashtext(%s))", (ip or '',))
        cur.execute("SELECT pg_advisory_xact_lock(724010, hashtext(%s))", (username,))
        u = one(cur, "SELECT *, coalesce(password_expires < now(), false) AS temp_expired FROM app_user WHERE username=%s AND active", username)
        lane = _device(request)
        if not (u and lane and one(cur, "SELECT 1 FROM known_device WHERE id=%s AND user_id=%s", lane, u['id'])): lane = ''
        f = one(cur, """SELECT count(*) n, extract(epoch FROM clock_timestamp() - max(at))::float ago FROM login_attempt WHERE username=%s AND device=%s AND NOT ok
                           AND at > now() - interval '1 day' AND at > coalesce((SELECT max(at) FROM login_attempt WHERE username=%s AND device=%s AND ok), '-infinity')""",
                username, lane, username, lane)
        wait = min(FIRST_WAIT * 2 ** min(f['n'] - FREE_TRIES, 10), LONGEST_WAIT) - f['ago'] if f['n'] >= FREE_TRIES else 0
        if not lane and ip:
            a = one(cur, "SELECT count(*) n, extract(epoch FROM clock_timestamp() - min(at))::float ago FROM login_attempt WHERE ip=%s AND device='' AND NOT ok AND at > now() - interval '15 minutes'", ip)
            if a['n'] >= LOCK_IP: wait = max(wait, 900 - a['ago'], 1)
        if wait <= 0:
            ok = passwords.matches(password, u and u['password_hash'])
            expired = ok and u['temp_expired']
            if ok and not expired and ask_code and u['mfa_on']:
                broken = u['mfa_key'] != mfa.key_id(SECRET)
                need_code = not broken and not (code or '').strip()
                if not broken and not need_code:
                    ok = _use_code(cur, u, code.strip()); bad_code = not ok
            if not need_code and not broken:       # half a sign-in is not a success: it must not reset the count of wrong codes
                cur.execute("INSERT INTO login_attempt(username, ip, ok, at, device) VALUES (%s,%s,%s,clock_timestamp(),%s)", (username, ip, ok and not expired, lane))
            if ok: cur.execute("DELETE FROM login_attempt WHERE at < now() - interval '1 year'")
    if wait > 0:
        raise HTTPException(429, f'Too many wrong passwords or codes. Wait {_wait_text(int(-(-wait // 1)))} and try again.')
    if broken:
        raise HTTPException(403, "This login's two-step sign-in was set up on a server with a different MSB_SECRET, so its codes can't be checked here. "
                                 f'On the office PC run: python set_password.py --reset-mfa {username}')
    if need_code: raise NeedCode()
    if bad_code: raise HTTPException(401, 'Wrong code, or it was already used. Wait for the next one and try again.')
    if expired: raise HTTPException(403, 'This temporary password has expired. Ask the owner for a new one (Users & logins).')
    if not ok and password in RETIRED:
        raise HTTPException(401, 'The old sample password no longer works. Ask the owner to set a new password for you under Users & logins.')
    if not ok: raise HTTPException(401, 'Wrong username or password.')
    return u


def _password_problem(cur, password, username, full_name, owner_id):
    return passwords.problem(password, username, full_name, *[x['name'] for x in all_(cur, "SELECT name FROM company WHERE owner_id=%s", owner_id)])


def _must_change(cur, u, password):
    """Temporary password, or an older one that today's rules wouldn't allow (only now, at sign-in, can that be seen)."""
    if u['must_change']: return True
    if not _password_problem(cur, password, u['username'], u['full_name'], u['owner_id'] or u['id']): return False
    cur.execute("UPDATE app_user SET must_change=true WHERE id=%s", (u['id'],))
    return True


def signed_in(request: Request, x_company: Optional[str] = Header(None)) -> Ctx:
    """Who is asking. Used directly only by what someone needs before their password and two-step sign-in are settled; everything else uses ctx."""
    ensure_schema()
    token = request.cookies.get(_cookie(request, _portal(request))[0])
    if not token: raise HTTPException(401, 'Please sign in.')
    with tx() as cur:
        u = one(cur, """SELECT u.id, u.username, u.full_name, u.role, u.owner_id, u.mfa_on, u.mfa_waived, u.must_change, s.id AS sid, coalesce(s.confirmed_until > now(), false) AS confirmed FROM user_session s JOIN app_user u ON u.id=s.user_id
                         WHERE s.id=%s AND s.expires_at > now() AND u.active""", _sid(token))
        if not u: raise HTTPException(401, 'Please sign in.')
        sid, mfa_on, confirmed, must_change, waived = (u.pop(k) for k in ('sid', 'mfa_on', 'confirmed', 'must_change', 'mfa_waived'))
        cid = None
        if x_company and x_company != 'ALL':
            if not re.fullmatch('[0-9]{1,9}', x_company): raise HTTPException(400, 'Unknown company.')
            c = one(cur, "SELECT id FROM company WHERE id=%s AND owner_id=%s", int(x_company), u['owner_id'] or u['id'])
            cid = c and c['id']
    return Ctx(u, cid, sid, mfa_on, confirmed, must_change, waived)


def own_password(c: Ctx = Depends(signed_in)) -> Ctx:
    if c.must_change: raise HTTPException(403, 'Choose your own password first.')
    return c


def _mfa_missing(c: Ctx):
    """Owners are asked to set it up before anything else, until they do, or choose to go without ("Not now", or Settings, Security)."""
    return c.role == 'admin' and not c.mfa_on and not c.mfa_waived


def ctx(c: Ctx = Depends(own_password)) -> Ctx:
    if _mfa_missing(c): raise HTTPException(403, 'Set up two-step sign-in first: the owner login needs it.')
    return c


def _confirmed(c: Ctx):
    """For actions that affect the whole system: a session alone is not enough, the password (and a code, if two-step sign-in is on) is asked for again."""
    if not c.confirmed: raise HTTPException(428, f"Confirm it's you: your password {'and a code are' if c.mfa_on else 'is'} needed for this.")


def company(c: Ctx = Depends(ctx)) -> Ctx:
    if not c.cid: raise HTTPException(400, 'Choose a company first.')
    return c


class Login(BaseModel):
    username: str
    password: str
    portal: Optional[str] = None
    code: Optional[str] = None           # from the authenticator app, when the login has two-step sign-in
    company_id: Optional[int] = None     # the company picked on the start screen


# each portal (separate page) only lets in its own roles; the owner can open all of them
PORTALS = {
    'admin': {'admin', 'bookkeeper', 'sales', 'store'},
    'sales': {'field_sales', 'admin'},
    'pos': {'cashier', 'sales', 'admin'},
}
PORTAL_NAME = {'admin': 'Office', 'sales': 'Field sales', 'pos': 'POS till'}


@app.post('/api/login')
def login(b: Login, request: Request, response: Response):
    ensure_schema()
    try:
        u = verify_password(b.username, b.password, request, b.code)
    except NeedCode:
        return {'mfa_required': True}        # nobody is signed in yet: the page asks for the code and sends everything again
    if b.portal and u['role'] not in PORTALS.get(b.portal, set()):
        home = next((p for p, roles in PORTALS.items() if u['role'] in roles), 'admin')
        raise HTTPException(403, f"This login is for the {PORTAL_NAME[home]} page (/{home}), not {PORTAL_NAME.get(b.portal, b.portal)}.")
    with tx() as cur:
        if b.company_id is not None and not one(cur, "SELECT 1 FROM company WHERE id=%s AND owner_id=%s", b.company_id, u['owner_id'] or u['id']):
            raise HTTPException(403, "This login doesn't belong to that company. Go back and choose your own company.")
        _must_change(cur, u, b.password)
        start_session(cur, request, response, u['id'], b.portal, confirmed=u['mfa_on'])
    return {'user': {k: u[k] for k in ('id', 'username', 'full_name', 'role')}}


@app.post('/api/logout')
def logout(request: Request, response: Response):
    """Ends this sign-in on the server too, so a copied cookie is worthless afterwards. Fine to call when already signed out."""
    ensure_schema()
    token = request.cookies.get(_cookie(request, _portal(request))[0])
    if token:
        with tx() as cur:
            cur.execute("DELETE FROM user_session WHERE id=%s", (_sid(token),))
    clear_cookie(request, response)
    return {'ok': True}


def _mfa_state(cur, c: Ctx):
    n = one(cur, "SELECT cardinality(mfa_recovery) n FROM app_user WHERE id=%s", c.user['id'])['n']
    return {'on': c.mfa_on, 'setup_needed': _mfa_missing(c), 'codes_left': n if c.mfa_on else 0}


@app.get('/api/me')
def me(c: Ctx = Depends(signed_in)):
    with tx() as cur:
        two_step = _mfa_state(cur, c)
        if c.must_change or two_step['setup_needed']:         # nothing about the business until the login is protected
            return {'user': c.user, 'permissions': [], 'sees_cost': False, 'companies': [], 'pos_company_id': None, 'mfa': two_step, 'password_change': c.must_change}
        comps = all_(cur, """SELECT id, code, name, currency_symbol, locked_until, source_system, imported_at, posting_method, fiscal_year_start,
                              first_period, cust_terms_days, cust_credit_limit, supp_terms_days FROM company WHERE owner_id=%s ORDER BY id""", c.boss)
    pos = next((x['id'] for x in comps if x['code'] == POS_COMPANY), comps[0]['id'] if comps else None)
    return {'user': c.user, 'permissions': sorted(ROLES[c.role]), 'sees_cost': c.role in SEES_COST, 'companies': comps, 'pos_company_id': pos, 'mfa': two_step, 'password_change': False}


# ---------------- two-step sign-in ----------------
class MfaStart(BaseModel):
    password: Optional[str] = None


class MfaCode(BaseModel):
    code: str


class Again(BaseModel):
    password: str
    code: Optional[str] = None


def _verify_me(c: Ctx, request: Request, password, code=None, ask_code=True):
    """Check the signed-in person's password (and code) again. Same limit on guessing as signing in."""
    try:
        verify_password(c.user['username'], password, request, code, ask_code)
    except NeedCode:
        raise Rule('Type the code from your authenticator app as well.')
    except HTTPException as e:
        if e.status_code == 401: raise Rule('Your current password is wrong.' if not code else 'Wrong password, or a wrong or already used code.')
        raise


@app.post('/api/me/mfa/start')
def mfa_start(b: MfaStart, request: Request, c: Ctx = Depends(own_password)):
    """Step 1: a fresh secret for the authenticator app. Nothing changes until a code from it is entered."""
    if c.mfa_on: raise Rule('Two-step sign-in is already on.')
    if not _mfa_missing(c): _verify_me(c, request, b.password or '', ask_code=False)
    nonce = mfa.new_nonce(); key = mfa.secret(SECRET, nonce)
    with tx() as cur:
        cur.execute("UPDATE app_user SET mfa_nonce=%s, mfa_key=%s, mfa_last_step=0 WHERE id=%s AND NOT mfa_on", (nonce, mfa.key_id(SECRET), c.user['id']))
    return {'secret': mfa.base32(key), 'qr': mfa.qr(mfa.uri(key, c.user['username']))}


@app.post('/api/me/mfa/enable')
def mfa_enable(b: MfaCode, request: Request, response: Response, c: Ctx = Depends(own_password)):
    """Step 2: the first code proves the app works. Turns it on, hands out recovery codes once, and ends other sessions."""
    with tx() as cur:
        u = one(cur, "SELECT * FROM app_user WHERE id=%s FOR UPDATE", c.user['id'])
        if u['mfa_on']: raise Rule('Two-step sign-in is already on.')
        step = u['mfa_nonce'] and mfa.match(mfa.secret(SECRET, u['mfa_nonce']), b.code, 0)
        if not step: raise Rule("That code isn't right. Check that your phone's date and time are set automatically, then type the newest code.")
        codes = mfa.new_recovery_codes()
        cur.execute("UPDATE app_user SET mfa_on=true, mfa_last_step=%s, mfa_recovery=%s, mfa_waived=false WHERE id=%s", (step, [mfa.recovery_hash(x) for x in codes], u['id']))
        end_sessions(cur, u['id'])
        start_session(cur, request, response, u['id'], confirmed=True)
        engine.audit(cur, None, u['id'], 'user', u['id'], 'mfa_on', {})
    return {'recovery_codes': codes}


@app.post('/api/me/mfa/skip')
def mfa_skip(c: Ctx = Depends(own_password)):
    """"Not now" on the owner's setup screen. Only for a login that is being asked: it can't switch off two-step sign-in that is on."""
    if not _mfa_missing(c): raise Rule('There is nothing to skip.')
    with tx() as cur:
        if one(cur, "UPDATE app_user SET mfa_waived=true WHERE id=%s AND role='admin' AND NOT mfa_on AND NOT mfa_waived RETURNING id", c.user['id']):
            engine.audit(cur, None, c.user['id'], 'user', c.user['id'], 'mfa_skipped', {})
    return {'ok': True}


@app.post('/api/me/mfa/codes')
def mfa_new_codes(b: Again, request: Request, c: Ctx = Depends(ctx)):
    """Replace the recovery codes (the old ones stop working)."""
    if not c.mfa_on: raise Rule('Two-step sign-in is off.')
    _verify_me(c, request, b.password, b.code)
    codes = mfa.new_recovery_codes()
    with tx() as cur:
        cur.execute("UPDATE app_user SET mfa_recovery=%s WHERE id=%s", ([mfa.recovery_hash(x) for x in codes], c.user['id']))
        engine.audit(cur, None, c.user['id'], 'user', c.user['id'], 'mfa_new_codes', {})
    return {'recovery_codes': codes}


MFA_OFF = "UPDATE app_user SET mfa_on=false, mfa_nonce=NULL, mfa_key=NULL, mfa_last_step=0, mfa_recovery='{}', mfa_waived=false"


@app.post('/api/me/mfa/disable')
def mfa_disable(b: Again, request: Request, c: Ctx = Depends(ctx)):
    """Turn it off for your own login, with the password and a code. An owner's choice is remembered, so they aren't asked to set it up
    again; a reset, or a change of role, forgets it."""
    if not c.mfa_on: raise Rule('Two-step sign-in is off.')
    _verify_me(c, request, b.password, b.code)
    with tx() as cur:
        cur.execute(MFA_OFF + " WHERE id=%s", (c.user['id'],))
        cur.execute("UPDATE app_user SET mfa_waived=(role='admin') WHERE id=%s", (c.user['id'],))
        engine.audit(cur, None, c.user['id'], 'user', c.user['id'], 'mfa_off', {})
    return {'ok': True}


@app.post('/api/me/confirm')
def confirm_me(b: Again, request: Request, c: Ctx = Depends(ctx)):
    """Password (and code, if two-step sign-in is on) again, before an action that affects the whole system. Holds for a few minutes, for this session only."""
    _verify_me(c, request, b.password, b.code)
    with tx() as cur:
        cur.execute("UPDATE user_session SET confirmed_until = now() + make_interval(mins => %s) WHERE id=%s", (CONFIRM_MINUTES, c.sid))
    return {'ok': True}


def _drop_foreign_mfa(cur):
    """After loading a backup made on a server with another MSB_SECRET: those codes can't be checked here, so two-step
    sign-in starts again (owners are made to set it up at their next sign-in)."""
    cur.execute(MFA_OFF + " WHERE mfa_nonce IS NOT NULL AND mfa_key IS DISTINCT FROM %s", (mfa.key_id(SECRET),))


# ---------------- master data ----------------
def _bal_sql(alias='x'):
    return f"(SELECT coalesce(sum(debit-credit),0) FROM gl_entry g WHERE g.account_id={alias}.account_id)"


@app.get('/api/customers')
def customers(q: str = '', c: Ctx = Depends(company)):
    if not (c.can('customers') or c.can('customers_view') or c.can('sales')): c.need('customers')
    with tx() as cur:
        return all_(cur, f"""SELECT x.id, x.code, x.name, x.city, x.phone, x.area, x.agent, x.credit_limit, x.credit_term_days,
                    {_bal_sql()} AS balance FROM customer x WHERE x.company_id=%s AND x.active
                    AND (x.code ILIKE %s OR x.name ILIKE %s) ORDER BY (upper(x.code)=upper(%s)) DESC, (x.code ILIKE %s) DESC, x.name LIMIT 300""", c.cid, f'%{q}%', f'%{q}%', q, f'{q}%')


@app.get('/api/customers/{cust_id}')
def customer(cust_id: int, c: Ctx = Depends(company)):
    c.need('customers')
    with tx() as cur:
        x = one(cur, f"SELECT x.*, {_bal_sql()} AS balance FROM customer x WHERE id=%s AND company_id=%s", cust_id, c.cid)
        if not x: raise HTTPException(404)
        x['open_documents'] = reports.open_items(cur, c.cid, 'customer', cust_id)
        x['overdue'] = sum((d['outstanding'] for d in x['open_documents'] if d['days'] > (x['credit_term_days'] or 30)), Decimal(0))
        return x


class Party(BaseModel):
    code: str
    name: str
    address: Optional[str] = None
    city: Optional[str] = None
    phone: Optional[str] = None
    area: Optional[str] = None
    agent: Optional[str] = None
    credit_limit: float = 0
    credit_term_days: int = 30


@app.post('/api/customers')
def add_customer(b: Party, c: Ctx = Depends(company)):
    c.need('customers')
    with tx() as cur:
        im = importer.Importer(cur, one(cur, "SELECT code FROM company WHERE id=%s", c.cid)['code'])
        im.acc = {}
        im.customer(b.code.upper(), b.name, 'C-' + b.code.upper(), address=b.address, city=b.city, phone=b.phone, area=b.area,
                    agent=b.agent, credit_limit=b.credit_limit, terms=b.credit_term_days)
        return one(cur, "SELECT id FROM customer WHERE company_id=%s AND code=%s", c.cid, b.code.upper())


@app.get('/api/suppliers')
def suppliers(q: str = '', c: Ctx = Depends(company)):
    c.need('purchases')
    with tx() as cur:
        return all_(cur, f"""SELECT x.id, x.code, x.name, x.phone, {_bal_sql()} AS balance FROM supplier x
                    WHERE x.company_id=%s AND (x.code ILIKE %s OR x.name ILIKE %s) ORDER BY (upper(x.code)=upper(%s)) DESC, (x.code ILIKE %s) DESC, x.name""", c.cid, f'%{q}%', f'%{q}%', q, f'{q}%')


@app.post('/api/suppliers')
def add_supplier(b: Party, c: Ctx = Depends(company)):
    c.need('purchases')
    with tx() as cur:
        im = importer.Importer(cur, one(cur, "SELECT code FROM company WHERE id=%s", c.cid)['code'])
        im.supplier(b.code.upper(), b.name, 'S-' + b.code.upper(), address=b.address, phone=b.phone)
        cur.execute("UPDATE supplier SET credit_term_days=%s WHERE company_id=%s AND code=%s", (b.credit_term_days, c.cid, b.code.upper()))
        return one(cur, "SELECT id FROM supplier WHERE company_id=%s AND code=%s", c.cid, b.code.upper())


def _by_location(cur, item_ids):
    """{item id: [{id, name, qty}, ...]}: how much of each item is in which stock location (places with none are left out)."""
    out = {}
    for r in all_(cur, """SELECT m.item_id, l.id, l.name, sum(m.qty) qty FROM stock_move m JOIN stock_location l ON l.id=m.location_id
                          WHERE m.item_id = ANY(%s) GROUP BY m.item_id, l.id HAVING sum(m.qty) <> 0 ORDER BY l.is_default DESC, upper(l.name)""", list(item_ids)):
        out.setdefault(r.pop('item_id'), []).append(r)
    return out


def _item_out(c, r):
    if c.role not in SEES_COST:
        r.pop('avg_cost', None); r.pop('stock_value', None)
    return r


@app.get('/api/items')
def items(q: str = '', low: bool = False, c: Ctx = Depends(company)):
    c.need('stock_view')
    with tx() as cur:
        rows = all_(cur, f"""SELECT i.id, i.code, i.description, i.item_group, i.base_uom, i.sell_price, i.barcode, i.reorder_level,
                i.qty_on_hand, i.avg_cost, i.stock_value, i.stock_control,
                (SELECT json_agg(json_build_object('uom',u.uom,'rate',u.rate,'price',u.price,'barcode',u.barcode) ORDER BY u.rate)
                   FROM item_uom u WHERE u.item_id=i.id) uoms
                FROM item i WHERE i.company_id=%s AND i.active
                AND (i.code ILIKE %s OR i.description ILIKE %s OR i.barcode=%s
                     OR EXISTS (SELECT 1 FROM item_uom u WHERE u.item_id=i.id AND u.barcode=%s))
                {"AND i.stock_control AND i.qty_on_hand <= i.reorder_level AND i.reorder_level > 0" if low else ""}
                ORDER BY (upper(i.code)=upper(%s) OR i.barcode=%s OR EXISTS (SELECT 1 FROM item_uom u WHERE u.item_id=i.id AND u.barcode=%s)) DESC,
                         (i.code ILIKE %s) DESC, i.code LIMIT 500""", c.cid, f'%{q}%', f'%{q}%', q, q, q, q, q, f'{q}%')
        places = _by_location(cur, [r['id'] for r in rows])
        for r in rows: r['locations'] = places.get(r['id'], [])
    return [_item_out(c, r) for r in rows]


@app.get('/api/items/barcode/{code}')
def by_barcode(code: str, c: Ctx = Depends(company)):
    c.need('stock_view')
    with tx() as cur:
        r = one(cur, """SELECT i.id, coalesce(u.uom, i.base_uom) uom, coalesce(u.rate,1) rate FROM item i
                        LEFT JOIN item_uom u ON u.item_id=i.id AND u.barcode=%s
                        WHERE i.company_id=%s AND (u.barcode=%s OR i.barcode=%s OR i.code=%s) LIMIT 1""", code, c.cid, code, code, code)
    if not r: raise HTTPException(404, 'No item with that barcode.')
    return r


@app.get('/api/items/{item_id}')
def item(item_id: int, c: Ctx = Depends(company)):
    c.need('stock_view')
    with tx() as cur:
        i = one(cur, "SELECT * FROM item WHERE id=%s AND company_id=%s", item_id, c.cid)
        if not i: raise HTTPException(404)
        i['uoms'] = all_(cur, "SELECT uom, rate, price, barcode FROM item_uom WHERE item_id=%s ORDER BY rate", item_id)
        i['locations'] = _by_location(cur, [item_id]).get(item_id, [])
        if c.role in SEES_COST:
            i['moves'] = all_(cur, """SELECT m.move_date, d.doc_type, d.doc_no, d.id document_id, m.qty, m.unit_cost, m.value, m.qty_after, m.avg_cost_after, l.name AS location
                                      FROM stock_move m JOIN document d ON d.id=m.document_id LEFT JOIN stock_location l ON l.id=m.location_id WHERE m.item_id=%s ORDER BY m.id DESC LIMIT 200""", item_id)
    return _item_out(c, i)


class ItemUnit(TypedDict, total=False):
    uom: Optional[str]
    rate: Optional[Number]
    price: Optional[Number]
    barcode: Optional[str]


class ItemIn(BaseModel):
    code: str
    description: str
    item_group: Optional[str] = None
    base_uom: str = 'UNIT'
    sell_price: float = 0
    barcode: Optional[str] = None
    reorder_level: float = 0
    uoms: list[ItemUnit] = []


@app.post('/api/items')
def save_item(b: ItemIn, c: Ctx = Depends(company)):
    c.need('stock')
    with tx() as cur:
        b.item_group = _category(cur, c.cid, b.item_group)
        im = importer.Importer(cur, one(cur, "SELECT code FROM company WHERE id=%s", c.cid)['code'])
        uoms = [(b.base_uom, 1, b.sell_price, b.barcode)] + [(u['uom'], u['rate'], u.get('price') or 0, u.get('barcode')) for u in b.uoms if u.get('uom') and D(u.get('rate')) != 1]
        iid = im.item(b.code.upper(), b.description, b.item_group, uoms, b.barcode, b.reorder_level)
        cur.execute("UPDATE item SET reorder_level=%s WHERE id=%s", (b.reorder_level, iid))
        return {'id': iid}


# ---------------- stock locations ----------------
class LocationIn(BaseModel):
    name: str


class LocationEdit(BaseModel):
    name: Optional[str] = None
    active: Optional[bool] = None
    is_default: Optional[bool] = None     # true: goods go here when nobody chooses
    is_till: Optional[bool] = None        # true: offered first when a till counter is opened


def _location_name(cur, cid, name, but=0):
    name = ' '.join(name.split())[:40]
    if not name: raise Rule('Give the location a name.')
    if one(cur, "SELECT 1 FROM stock_location WHERE company_id=%s AND upper(name)=upper(%s) AND id<>%s", cid, name, but): raise Rule(f'There is already a location called "{name}".')
    return name


@app.get('/api/stock-locations')
def list_locations(c: Ctx = Depends(company)):
    c.need('stock_view')
    with tx() as cur:
        engine.default_location(cur, c.cid)
        return all_(cur, """SELECT l.id, l.name, l.active, l.is_default, l.is_till,
                                (SELECT count(*) FROM (SELECT 1 FROM stock_move m WHERE m.location_id=l.id GROUP BY m.item_id HAVING sum(m.qty) <> 0) x) items,
                                (l.is_default OR l.is_till OR EXISTS (SELECT 1 FROM stock_move m WHERE m.location_id=l.id) OR EXISTS (SELECT 1 FROM pos_shift s WHERE s.location_id=l.id)
                                 OR EXISTS (SELECT 1 FROM document d WHERE l.id IN (d.location_id, d.to_location_id))) used
                            FROM stock_location l WHERE l.company_id=%s ORDER BY l.is_default DESC, l.active DESC, upper(l.name)""", c.cid)


@app.post('/api/stock-locations')
def add_location(b: LocationIn, c: Ctx = Depends(company)):
    c.need('stock')
    with tx() as cur:
        engine.default_location(cur, c.cid)
        name = _location_name(cur, c.cid, b.name)
        lid = one(cur, "INSERT INTO stock_location (company_id, name) VALUES (%s,%s) RETURNING id", c.cid, name)['id']
        engine.audit(cur, c.cid, c.user['id'], 'stock_location', lid, 'create', {'name': name})
    return {'id': lid, 'name': name}


@app.put('/api/stock-locations/{lid}')
def edit_location(lid: int, b: LocationEdit, c: Ctx = Depends(company)):
    """Rename a place, switch it on or off, or make it the default or the till's place. Goods must be moved out before it is switched off."""
    c.need('stock')
    with tx() as cur:
        l = one(cur, "SELECT * FROM stock_location WHERE id=%s AND company_id=%s FOR UPDATE", lid, c.cid)
        if not l: raise HTTPException(404)
        done = {}
        if b.name is not None and b.name.strip() != l['name']:
            done['name'] = _location_name(cur, c.cid, b.name, lid); done['was'] = l['name']
            cur.execute("UPDATE stock_location SET name=%s WHERE id=%s", (done['name'], lid))
        if b.active is not None and b.active != l['active']:
            if not b.active:
                if l['is_default']: raise Rule('This is the default location. Make another one the default first.')
                if one(cur, "SELECT 1 FROM stock_move WHERE location_id=%s GROUP BY item_id HAVING sum(qty) <> 0 LIMIT 1", lid):
                    raise Rule(f"There is still stock at {l['name']}. Move it out with a stock transfer first.")
                if one(cur, "SELECT 1 FROM pos_shift WHERE location_id=%s AND closed_at IS NULL", lid): raise Rule('A till is selling from this location. Close the counter first.')
                cur.execute("UPDATE stock_location SET is_till=false WHERE id=%s", (lid,))
            cur.execute("UPDATE stock_location SET active=%s WHERE id=%s", (b.active, lid)); done['active'] = b.active
        on = l['active'] if b.active is None else b.active
        for k, want in (('is_default', b.is_default), ('is_till', b.is_till)):
            if want is None or want == l[k]: continue
            if want and not on: raise Rule('Switch the location on first.')
            if k == 'is_default' and not want: raise Rule('Choose another location as the default instead.')
            cur.execute(f"UPDATE stock_location SET {k}=false WHERE company_id=%s AND {k}", (c.cid,))
            cur.execute(f"UPDATE stock_location SET {k}=%s WHERE id=%s", (want, lid)); done[k] = want
        if done: engine.audit(cur, c.cid, c.user['id'], 'stock_location', lid, 'edit', done)
    return {'ok': True}


@app.delete('/api/stock-locations/{lid}')
def delete_location(lid: int, c: Ctx = Depends(company)):
    c.need('stock')
    with tx() as cur:
        l = one(cur, "SELECT * FROM stock_location WHERE id=%s AND company_id=%s FOR UPDATE", lid, c.cid)
        if not l: raise HTTPException(404)
        if l['is_default'] or l['is_till'] or one(cur, """SELECT 1 WHERE EXISTS (SELECT 1 FROM stock_move WHERE location_id=%s) OR EXISTS (SELECT 1 FROM pos_shift WHERE location_id=%s)
                OR EXISTS (SELECT 1 FROM document WHERE %s IN (location_id, to_location_id))""", lid, lid, lid):
            raise Rule(f"{l['name']} is in use or has a history, so it can't be deleted. Switch it off instead.")
        cur.execute("DELETE FROM stock_location WHERE id=%s", (lid,))
        engine.audit(cur, c.cid, c.user['id'], 'stock_location', lid, 'delete', {'name': l['name']})
    return {'ok': True}


# ---------------- product categories ----------------
def _sync_categories(cur, cid):
    """Categories that items already use (e.g. after an import) join the list."""
    cur.execute("""INSERT INTO item_category (company_id, name) SELECT DISTINCT ON (upper(trim(item_group))) %s, trim(item_group) FROM item
                   WHERE company_id=%s AND coalesce(trim(item_group),'') <> '' ORDER BY upper(trim(item_group)), trim(item_group) ON CONFLICT DO NOTHING""", (cid, cid))


def _category(cur, cid, name):
    """An item's category must be one of the company's categories (or none)."""
    if not (name or '').strip(): return None
    row = one(cur, "SELECT name FROM item_category WHERE company_id=%s AND upper(name)=upper(%s)", cid, name.strip())
    if not row: raise Rule(f'"{name.strip()}" is not one of your product categories. Add it to the list first (Items & stock → Categories).')
    return row['name']


class CategoryIn(BaseModel):
    name: str


@app.get('/api/item-categories')
def list_categories(c: Ctx = Depends(company)):
    if not (c.can('stock') or c.can('stock_view') or c.can('sales')): c.need('stock')
    with tx() as cur:
        _sync_categories(cur, c.cid)
        return all_(cur, """SELECT k.id, k.name, (SELECT count(*) FROM item i WHERE i.company_id=k.company_id AND upper(trim(i.item_group))=upper(k.name)) items
                            FROM item_category k WHERE k.company_id=%s ORDER BY upper(k.name)""", c.cid)


@app.post('/api/item-categories')
def add_category(b: CategoryIn, c: Ctx = Depends(company)):
    c.need('stock')
    name = ' '.join(b.name.split())[:60]
    if not name: raise Rule('Give the category a name.')
    with tx() as cur:
        if one(cur, "SELECT 1 FROM item_category WHERE company_id=%s AND upper(name)=upper(%s)", c.cid, name): raise Rule(f'The category "{name}" already exists.')
        kid = one(cur, "INSERT INTO item_category (company_id, name) VALUES (%s,%s) RETURNING id", c.cid, name)['id']
        engine.audit(cur, c.cid, c.user['id'], 'item_category', kid, 'create', {'name': name})
    return {'id': kid, 'name': name}


@app.put('/api/item-categories/{kid}')
def rename_category(kid: int, b: CategoryIn, c: Ctx = Depends(company)):
    """Renaming a category renames it on every item in it."""
    c.need('stock')
    name = ' '.join(b.name.split())[:60]
    if not name: raise Rule('Give the category a name.')
    with tx() as cur:
        k = one(cur, "SELECT * FROM item_category WHERE id=%s AND company_id=%s", kid, c.cid)
        if not k: raise HTTPException(404)
        if one(cur, "SELECT 1 FROM item_category WHERE company_id=%s AND upper(name)=upper(%s) AND id<>%s", c.cid, name, kid): raise Rule(f'The category "{name}" already exists.')
        cur.execute("UPDATE item SET item_group=%s WHERE company_id=%s AND upper(trim(item_group))=upper(%s)", (name, c.cid, k['name']))
        n = cur.rowcount
        cur.execute("UPDATE item_category SET name=%s WHERE id=%s", (name, kid))
        engine.audit(cur, c.cid, c.user['id'], 'item_category', kid, 'rename', {'from': k['name'], 'to': name, 'items': n})
    return {'ok': True, 'items_renamed': n}


@app.delete('/api/item-categories/{kid}')
def delete_category(kid: int, c: Ctx = Depends(company)):
    c.need('stock')
    with tx() as cur:
        k = one(cur, "SELECT * FROM item_category WHERE id=%s AND company_id=%s", kid, c.cid)
        if not k: raise HTTPException(404)
        n = one(cur, "SELECT count(*) n FROM item WHERE company_id=%s AND upper(trim(item_group))=upper(%s)", c.cid, k['name'])['n']
        if n: raise Rule(f'{n} item{"s are" if n > 1 else " is"} in this category. Move {"them" if n > 1 else "it"} to another category first.')
        cur.execute("DELETE FROM item_category WHERE id=%s", (kid,))
        engine.audit(cur, c.cid, c.user['id'], 'item_category', kid, 'delete', {'name': k['name']})
    return {'ok': True}


@app.get('/api/accounts')
def accounts(all: bool = False, parties: bool = False, c: Ctx = Depends(company)):
    """Account list for pickers (active accounts only). Till and field roles don't use it at all; balances (bank, sales,
    profit) only for roles that do the accounting. all=1 (accounting roles): inactive accounts too, with what may be done."""
    if c.role in ('cashier', 'field_sales'): raise HTTPException(403, "You don't have permission for this.")
    if all: c.need('accounting')
    with tx() as cur:
        rows = all_(cur, f"""SELECT a.id, a.code, a.name, a.type, a.special, a.parent_id, a.active,
                    (SELECT coalesce(sum(debit-credit),0) FROM gl_entry g WHERE g.account_id=a.id) balance
                    FROM account a WHERE a.company_id=%s AND coalesce(a.special,'') NOT IN ('CUSTOMER','SUPPLIER')
                    {'' if all else 'AND a.active'} ORDER BY a.code""", c.cid)
        if all:
            for r in rows:
                r['system'] = _is_system(cur, c.cid, r)
                r['used'] = _account_used(cur, r['id'])
        if all and parties:   # each customer's and supplier's own account (read-only here; managed from the customer or supplier)
            rows += all_(cur, """SELECT a.id, a.code, a.name, a.type, a.special, a.parent_id, a.active,
                        (SELECT coalesce(sum(debit-credit),0) FROM gl_entry g WHERE g.account_id=a.id) balance,
                        coalesce(cu.id, su.id) party_id, CASE WHEN cu.id IS NOT NULL THEN 'customer' ELSE 'supplier' END party
                        FROM account a LEFT JOIN customer cu ON cu.account_id=a.id LEFT JOIN supplier su ON su.account_id=a.id
                        WHERE a.company_id=%s AND a.special IN ('CUSTOMER','SUPPLIER') ORDER BY a.code""", c.cid)
    if not c.can('accounting'):
        for r in rows: r.pop('balance', None)
    return rows


# ---------------- chart of accounts: create, edit, deactivate, delete ----------------
ACCOUNT_TYPES = ('asset', 'liability', 'equity', 'income', 'cogs', 'expense')
SYSTEM_SPECIALS = ('CASH', 'BANK', 'AR_CONTROL', 'AP_CONTROL', 'STOCK', 'GRNI', 'RETAINED', 'OB_SUSPENSE', 'SALES', 'SALES_RETURN',
                   'COGS', 'PURCHASES', 'STOCK_ADJ', 'DUE_SISTER')


def _is_system(cur, cid, a):
    """The account the posting rules use for a role (the first one with that role). Extra bank or cash accounts are ordinary."""
    if a.get('special') not in SYSTEM_SPECIALS: return False
    first = one(cur, "SELECT min(id) m FROM account WHERE company_id=%s AND special=%s", cid, a['special'])['m']
    return first == a['id']


def _account_used(cur, aid):
    """Why an account can't be deleted (empty list = never used)."""
    checks = [("ledger entries", "SELECT count(*) n FROM gl_entry WHERE account_id=%s"),
              ("document lines", "SELECT count(*) n FROM document_line WHERE account_id=%s"),
              ("documents (bank / transfer account)", "SELECT count(*) n FROM document WHERE bank_account_id=%s OR to_account_id=%s"),
              ("till payment types", "SELECT count(*) n FROM pos_paytype WHERE account_id=%s"),
              ("sub-accounts", "SELECT count(*) n FROM account WHERE parent_id=%s")]
    out = []
    for name, sql in checks:
        n = one(cur, sql, *([aid] * sql.count('%s')))['n']
        if n: out.append(f'{n} {name}')
    return out


class AccountIn(BaseModel):
    code: str
    name: str
    type: str
    bank_or_cash: Optional[str] = None      # 'bank' / 'cash': appears in the payment and till screens
    active: bool = True


def _check_account(b: AccountIn):
    code = b.code.strip().upper()
    if not re.fullmatch(r'[A-Z0-9][A-Z0-9._-]{0,19}', code): raise Rule('Account code: up to 20 letters, digits, dots or dashes, no spaces.')
    if not b.name.strip(): raise Rule('Give the account a name.')
    if b.type not in ACCOUNT_TYPES: raise Rule('Choose the account type.')
    if b.bank_or_cash not in (None, '', 'bank', 'cash'): raise Rule('Bank or cash must be "bank", "cash" or empty.')
    if b.bank_or_cash and b.type != 'asset': raise Rule('A bank or cash account must be an asset.')
    return code


@app.post('/api/accounts')
def create_account(b: AccountIn, c: Ctx = Depends(company)):
    c.need('accounting')
    code = _check_account(b)
    with tx() as cur:
        if one(cur, "SELECT 1 FROM account WHERE company_id=%s AND upper(code)=%s", c.cid, code): raise Rule(f'Account code {code} is already used.')
        aid = one(cur, "INSERT INTO account(company_id,code,name,type,special,active) VALUES (%s,%s,%s,%s,%s,true) RETURNING id",
                  c.cid, code, b.name.strip(), b.type, (b.bank_or_cash or '').upper() or None)['id']
        engine.audit(cur, c.cid, c.user['id'], 'account', aid, 'create', {'code': code, 'name': b.name.strip(), 'type': b.type, 'bank_or_cash': b.bank_or_cash})
    return {'id': aid}


@app.put('/api/accounts/{aid}')
def edit_account(aid: int, b: AccountIn, c: Ctx = Depends(company)):
    c.need('accounting')
    code = _check_account(b)
    with tx() as cur:
        a = one(cur, "SELECT * FROM account WHERE id=%s AND company_id=%s", aid, c.cid)
        if not a or a['special'] in ('CUSTOMER', 'SUPPLIER'): raise HTTPException(404, 'Account not found. Customer and supplier accounts are changed from the customer or supplier.')
        system = _is_system(cur, c.cid, a)
        if one(cur, "SELECT 1 FROM account WHERE company_id=%s AND upper(code)=%s AND id<>%s", c.cid, code, aid): raise Rule(f'Account code {code} is already used.')
        has_entries = one(cur, "SELECT 1 FROM gl_entry WHERE account_id=%s LIMIT 1", aid)
        if b.type != a['type'] and (system or has_entries):
            raise Rule('The type of this account can\'t change: ' + ('the posting rules use it.' if system else 'it already has ledger entries (that would move past amounts between the profit and loss and the balance sheet). Create a new account and move the balance with a journal.'))
        special = a['special']
        wanted = (b.bank_or_cash or '').upper() or None
        if special in ('BANK', 'CASH') or special is None:
            if system and wanted != special: raise Rule(f'This is the main {special.lower()} account the posting rules use; it stays a {special.lower()} account.')
            special = wanted if not system else special
        elif wanted: raise Rule('A system account can\'t become a bank or cash account.')
        if not b.active and a['active']:
            if system: raise Rule('This account is used by the posting rules and can\'t be switched off.')
            bal = one(cur, "SELECT coalesce(sum(debit-credit),0) s FROM gl_entry WHERE account_id=%s", aid)['s']
            if D(bal) != 0: raise Rule(f'Bring the balance to zero first (it is {D(bal):,.2f}); an account with money in it can\'t be hidden.')
            if one(cur, "SELECT 1 FROM pos_paytype WHERE account_id=%s AND active", aid): raise Rule('A till payment type still pays into this account.')
        cur.execute("UPDATE account SET code=%s, name=%s, type=%s, special=%s, active=%s WHERE id=%s",
                    (code, b.name.strip(), b.type, special, b.active, aid))
        changes = {k: [a[k], v] for k, v in (('code', code), ('name', b.name.strip()), ('type', b.type), ('special', special), ('active', b.active)) if a[k] != v}
        if changes: engine.audit(cur, c.cid, c.user['id'], 'account', aid, 'edit', changes)
    return {'ok': True}


@app.delete('/api/accounts/{aid}')
def delete_account(aid: int, c: Ctx = Depends(company)):
    c.need('accounting')
    with tx() as cur:
        a = one(cur, "SELECT * FROM account WHERE id=%s AND company_id=%s", aid, c.cid)
        if not a or a['special'] in ('CUSTOMER', 'SUPPLIER'): raise HTTPException(404, 'Account not found.')
        if _is_system(cur, c.cid, a): raise Rule('This account is used by the posting rules and can\'t be deleted.')
        used = _account_used(cur, aid)
        if used: raise Rule(f'This account has been used ({", ".join(used)}), so it is kept for the records. Switch it off instead (its balance must be zero).')
        cur.execute("DELETE FROM account WHERE id=%s", (aid,))
        engine.audit(cur, c.cid, c.user['id'], 'account', aid, 'delete', {'code': a['code'], 'name': a['name']})
    return {'ok': True}


@app.get('/api/accounts/{acc_id}/ledger')
def ledger(acc_id: int, c: Ctx = Depends(company)):
    c.need('accounting')
    with tx() as cur:
        return all_(cur, """SELECT g.id, g.entry_date, d.doc_type, d.doc_no, d.id document_id, g.description, g.debit, g.credit, g.cleared_on,
                    sum(g.debit-g.credit) OVER (ORDER BY g.entry_date, g.id) running
                    FROM gl_entry g JOIN document d ON d.id=g.document_id WHERE g.account_id=%s AND g.company_id=%s
                    ORDER BY g.entry_date DESC, g.id DESC LIMIT 1000""", acc_id, c.cid)


# ---------------- documents ----------------
class Line(BaseModel):
    item_id: Optional[int] = None
    description: Optional[str] = None
    qty: float = 0
    uom: Optional[str] = None
    uom_rate: float = 1
    unit_price: float = 0
    discount: float = 0
    account_id: Optional[int] = None
    debit: float = 0
    credit: float = 0


class Match(TypedDict):
    to_doc_id: int
    amount: Number


class DocIn(BaseModel):
    doc_type: str
    doc_date: datetime.date
    customer_id: Optional[int] = None
    supplier_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    to_account_id: Optional[int] = None
    location_id: Optional[int] = None        # where the goods go out or come in (none = the default location)
    to_location_id: Optional[int] = None     # ST: where they are moved to
    description: Optional[str] = None
    reference: Optional[str] = None
    total: float = 0
    source_doc_id: Optional[int] = None
    lines: list[Line] = []
    post: bool = False
    allocations: list[Match] = []   # for OR/PV/CN
    auto_match: bool = False


def _validate(cur, cid, b):
    """Reject impossible input before anything is written."""
    t = b.doc_type
    if t not in DOC_PERM or t == 'OB': raise Rule(f'Unknown document type {t}.')
    owned = lambda table, i: i is None or one(cur, f"SELECT 1 FROM {table} WHERE id=%s AND company_id=%s", i, cid)
    off = lambda i: i is not None and one(cur, "SELECT 1 FROM account WHERE id=%s AND NOT active", i)
    if not owned('customer', b.customer_id): raise Rule('That customer belongs to another company.')
    if not owned('supplier', b.supplier_id): raise Rule('That supplier belongs to another company.')
    for a in (b.bank_account_id, b.to_account_id):
        if not owned('account', a): raise Rule('That account belongs to another company.')
        if off(a): raise Rule('That account is switched off. Switch it back on in the chart of accounts, or choose another.')
    if t == 'TR' and b.bank_account_id and b.bank_account_id == b.to_account_id: raise Rule('Choose two different accounts.')
    if t in ('OR', 'PV', 'TR') and b.post and D(b.total) <= 0: raise Rule('Enter an amount greater than zero.')
    if t not in engine.STOCK_DOCS: b.location_id = None
    if t != 'ST': b.to_location_id = None
    for a in (b.location_id, b.to_location_id):
        if not owned('stock_location', a): raise Rule('That stock location belongs to another company.')
        if a and one(cur, "SELECT 1 FROM stock_location WHERE id=%s AND NOT active", a): raise Rule('That stock location is switched off. Choose another, or switch it back on.')
    if t == 'ST':
        if not (b.location_id and b.to_location_id): raise Rule('Choose where the goods are moved from and to.')
        if b.location_id == b.to_location_id: raise Rule('Choose two different locations.')
        for l in b.lines: l.unit_price = l.discount = 0          # moving goods has no price
    for i, l in enumerate(b.lines, 1):
        if t == 'ST' and not l.item_id: raise Rule(f'Line {i}: choose an item.')
        if not owned('item', l.item_id) or not owned('account', l.account_id): raise Rule(f'Line {i}: item or account belongs to another company.')
        if off(l.account_id): raise Rule(f'Line {i}: that account is switched off.')
        if D(l.unit_price) < 0 or D(l.discount) < 0 or D(l.debit) < 0 or D(l.credit) < 0: raise Rule(f'Line {i}: amounts cannot be negative.')
        if D(l.uom_rate) <= 0: raise Rule(f'Line {i}: unit conversion must be greater than zero.')
        if t == 'AJ':
            if D(l.qty) == 0: raise Rule(f'Line {i}: enter a quantity to add or remove.')
        elif t not in ('JE',) and (l.item_id or l.description or l.account_id) and D(l.qty) <= 0:
            raise Rule(f'Line {i}: quantity must be greater than zero. Use a credit note for returns.')
        if D(l.discount) > D(l.qty) * D(l.unit_price) and t != 'AJ': raise Rule(f'Line {i}: discount is more than the line amount.')
        if abs(D(l.qty)) > 1000000 or D(l.unit_price) > 100000000: raise Rule(f'Line {i}: quantity or price is far too large; check what was typed or scanned.')
    if b.source_doc_id and not owned('document', b.source_doc_id): raise Rule('Source document belongs to another company.')


def _write_lines(cur, doc_id, lines):
    cur.execute("DELETE FROM document_line WHERE document_id=%s", (doc_id,))
    total = Decimal(0)
    for i, l in enumerate(lines):
        amount = r2(D(l.qty) * D(l.unit_price) - D(l.discount))
        total += amount
        desc = l.description
        if not desc and l.item_id:
            desc = one(cur, "SELECT description FROM item WHERE id=%s", l.item_id)['description']
        cur.execute("""INSERT INTO document_line(document_id,seq,item_id,description,qty,uom,uom_rate,unit_price,discount,amount,account_id,debit,credit)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (doc_id, i + 1, l.item_id, desc, l.qty, l.uom, l.uom_rate or 1, l.unit_price, l.discount, amount, l.account_id, l.debit, l.credit))
    return r2(total)


def _finish(cur, c, doc_id, b):
    t = b.doc_type
    if t in ('OR', 'PV', 'TR'):
        cur.execute("UPDATE document SET total=%s WHERE id=%s", (r2(b.total), doc_id))
    if b.post:
        engine.post(cur, doc_id, c.user['id'])
        for a in b.allocations:
            if D(a.get('amount')) > 0: engine.allocate(cur, doc_id, a['to_doc_id'], a['amount'], c.user['id'])
        if b.auto_match and t in ('OR', 'PV', 'CN'): engine.auto_allocate(cur, doc_id, c.user['id'])


@app.post('/api/documents')
def create_doc(b: DocIn, c: Ctx = Depends(company)):
    c.need(DOC_PERM.get(b.doc_type, 'accounting'))
    with tx() as cur:
        _validate(cur, c.cid, b)
        no = engine.next_no(cur, c.cid, b.doc_type)
        d = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,customer_id,supplier_id,bank_account_id,to_account_id,location_id,to_location_id,
                        description,reference,source_doc_id,created_by) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                c.cid, b.doc_type, no, b.doc_date, b.customer_id, b.supplier_id, b.bank_account_id, b.to_account_id, b.location_id, b.to_location_id,
                b.description, b.reference, b.source_doc_id, c.user['id'])
        total = _write_lines(cur, d['id'], b.lines)
        cur.execute("UPDATE document SET total=%s WHERE id=%s", (total, d['id']))
        engine.audit(cur, c.cid, c.user['id'], 'document', d['id'], 'create', {'doc_no': no})
        _finish(cur, c, d['id'], b)
        return {'id': d['id'], 'doc_no': no}


@app.put('/api/documents/{doc_id}')
def update_doc(doc_id: int, b: DocIn, c: Ctx = Depends(company)):
    c.need(DOC_PERM.get(b.doc_type, 'accounting'))
    with tx() as cur:
        d = one(cur, "SELECT * FROM document WHERE id=%s AND company_id=%s FOR UPDATE", doc_id, c.cid)
        if not d: raise HTTPException(404)
        if d['status'] != 'draft': raise Rule('Only drafts can be edited. Cancel and re-enter a posted document.')
        if b.doc_type != d['doc_type']: raise Rule("A document's type can't be changed.")
        _validate(cur, c.cid, b)
        cur.execute("""UPDATE document SET doc_date=%s, customer_id=%s, supplier_id=%s, bank_account_id=%s, to_account_id=%s, location_id=%s, to_location_id=%s,
                       description=%s, reference=%s WHERE id=%s""", (b.doc_date, b.customer_id, b.supplier_id, b.bank_account_id,
                       b.to_account_id, b.location_id, b.to_location_id, b.description, b.reference, doc_id))
        total = _write_lines(cur, doc_id, b.lines)
        cur.execute("UPDATE document SET total=%s WHERE id=%s", (total, doc_id))
        engine.audit(cur, c.cid, c.user['id'], 'document', doc_id, 'edit', {'doc_no': d['doc_no']})
        _finish(cur, c, doc_id, b)
        return {'id': doc_id, 'doc_no': d['doc_no']}


@app.get('/api/documents')
def list_docs(type: str, q: str = '', status: str = '', open_only: bool = False, party_id: Optional[int] = None, c: Ctx = Depends(company)):
    types = type.split(',')
    for t in types: c.need(DOC_PERM.get(t, 'accounting'))
    with tx() as cur:
        rows = all_(cur, f"""SELECT d.id, d.doc_type, d.doc_no, d.doc_date, d.status, d.total, d.closed, d.reference, d.description,
                coalesce(cu.name, s.name) party, coalesce(cu.code, s.code) party_code, d.source_doc_id,
                (SELECT doc_no FROM document x WHERE x.id=d.source_doc_id) source_no,
                d.total - (SELECT coalesce(sum(amount),0) FROM allocation a WHERE a.to_doc_id=d.id) outstanding,
                d.total - (SELECT coalesce(sum(amount),0) FROM allocation a WHERE a.from_doc_id=d.id) unapplied,
                (SELECT json_agg(json_build_object('doc_id', x.id, 'doc_no', x.doc_no, 'amount', a.amount, 'date', x.doc_date) ORDER BY x.doc_date, x.id)
                   FROM allocation a JOIN document x ON x.id=a.to_doc_id WHERE a.from_doc_id=d.id) pays,
                (SELECT json_agg(json_build_object('doc_id', x.id, 'doc_no', x.doc_no, 'amount', a.amount, 'date', x.doc_date) ORDER BY x.doc_date, x.id)
                   FROM allocation a JOIN document x ON x.id=a.from_doc_id WHERE a.to_doc_id=d.id) paid_by,
                u.full_name created_by, lo.name location_name, lt.name to_location_name
                FROM document d LEFT JOIN stock_location lo ON lo.id=d.location_id LEFT JOIN stock_location lt ON lt.id=d.to_location_id LEFT JOIN customer cu ON cu.id=d.customer_id LEFT JOIN supplier s ON s.id=d.supplier_id
                LEFT JOIN app_user u ON u.id=d.created_by
                WHERE d.company_id=%s AND d.doc_type = ANY(%s) AND d.doc_type <> 'OB'
                AND (d.doc_no ILIKE %s OR coalesce(cu.name,s.name,'') ILIKE %s OR coalesce(cu.code,s.code,'') ILIKE %s OR coalesce(d.reference,'') ILIKE %s
                     OR EXISTS (SELECT 1 FROM allocation a JOIN document x ON x.id IN (a.from_doc_id, a.to_doc_id) AND x.id<>d.id
                                WHERE (a.from_doc_id=d.id OR a.to_doc_id=d.id) AND x.doc_no ILIKE %s))
                {"AND d.status=%s" if status else "AND %s::text=''"}
                {"AND NOT d.closed AND d.status='posted'" if open_only else ""}
                {"AND (d.customer_id=%s OR d.supplier_id=%s)" if party_id else "AND %s::int IS NULL AND %s::int IS NULL"}
                ORDER BY d.doc_date DESC, d.id DESC LIMIT 500""", c.cid, types, f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%', f'%{q}%', status, party_id, party_id)
    return rows


@app.get('/api/documents/{doc_id}')
def get_doc(doc_id: int, c: Ctx = Depends(company)):
    with tx() as cur:
        d = one(cur, """SELECT d.*, cu.name customer_name, cu.code customer_code, s.name supplier_name, s.code supplier_code,
                        coalesce(cu.address, s.address) party_address, cu.city party_city, coalesce(cu.phone, s.phone) party_phone,
                        coalesce(cu.credit_term_days, s.credit_term_days) terms_days,
                        (SELECT name FROM account a WHERE a.id=d.bank_account_id) bank_account_name, (SELECT name FROM account a WHERE a.id=d.to_account_id) to_account_name,
                        (SELECT doc_no FROM document x WHERE x.id=d.source_doc_id) source_no, u.full_name created_by_name,
                        (SELECT name FROM stock_location l WHERE l.id=d.location_id) location_name, (SELECT name FROM stock_location l WHERE l.id=d.to_location_id) to_location_name
                        FROM document d LEFT JOIN customer cu ON cu.id=d.customer_id LEFT JOIN supplier s ON s.id=d.supplier_id
                        LEFT JOIN app_user u ON u.id=d.created_by WHERE d.id=%s AND d.company_id=%s""", doc_id, c.cid)
        if not d: raise HTTPException(404)
        c.need(DOC_PERM.get(d['doc_type'], 'accounting'))
        d['lines'] = all_(cur, """SELECT l.*, i.code item_code, a.code account_code, a.name account_name FROM document_line l
                                  LEFT JOIN item i ON i.id=l.item_id LEFT JOIN account a ON a.id=l.account_id WHERE document_id=%s ORDER BY seq""", doc_id)
        if c.role not in SEES_COST:
            for l in d['lines']: l.pop('unit_cost', None)
        d['gl'] = all_(cur, """SELECT a.code, a.name, g.debit, g.credit, g.description FROM gl_entry g JOIN account a ON a.id=g.account_id
                               WHERE g.document_id=%s ORDER BY g.debit DESC, g.id""", doc_id) if c.can('accounting') or c.role in SEES_COST else []
        d['allocations'] = all_(cur, """SELECT a.id, a.amount, x.id doc_id, x.doc_no, x.doc_type, x.doc_date, x.reference, x.total doc_total,
                                        ba.name method FROM allocation a
                                        JOIN document x ON x.id = CASE WHEN a.from_doc_id=%s THEN a.to_doc_id ELSE a.from_doc_id END
                                        LEFT JOIN account ba ON ba.id = x.bank_account_id
                                        WHERE a.from_doc_id=%s OR a.to_doc_id=%s ORDER BY x.doc_date, x.id""", doc_id, doc_id, doc_id)
        d['outstanding'] = engine.outstanding(cur, doc_id)
        d['unapplied'] = engine.unapplied(cur, doc_id) if d['doc_type'] in ('OR', 'PV', 'CN') else None
        d['children'] = all_(cur, "SELECT id, doc_type, doc_no, status FROM document WHERE source_doc_id=%s", doc_id)
        d['history'] = all_(cur, """SELECT l.at, l.action, l.detail, u.full_name FROM audit_log l LEFT JOIN app_user u ON u.id=l.user_id
                                    WHERE l.entity='document' AND l.entity_id=%s AND l.company_id=%s ORDER BY l.at""", doc_id, c.cid)
        d['can_convert_to'] = CONVERT.get(d['doc_type'], []) if d['status'] == 'posted' and not d['closed'] else []
        return d


@app.post('/api/documents/{doc_id}/post')
def post_doc(doc_id: int, c: Ctx = Depends(company)):
    with tx() as cur:
        d = one(cur, "SELECT doc_type FROM document WHERE id=%s AND company_id=%s", doc_id, c.cid)
        if not d: raise HTTPException(404)
        c.need(DOC_PERM.get(d['doc_type'], 'accounting'))
        engine.post(cur, doc_id, c.user['id'])
    return {'ok': True}


@app.post('/api/documents/{doc_id}/cancel')
def cancel_doc(doc_id: int, c: Ctx = Depends(company)):
    with tx() as cur:
        d = one(cur, "SELECT doc_type FROM document WHERE id=%s AND company_id=%s", doc_id, c.cid)
        if not d: raise HTTPException(404)
        c.need(DOC_PERM.get(d['doc_type'], 'accounting'))
        engine.cancel(cur, doc_id, c.user['id'])
    return {'ok': True}


@app.post('/api/documents/{doc_id}/convert/{to}')
def convert(doc_id: int, to: str, c: Ctx = Depends(company)):
    """Create a draft of the next document in the chain (e.g. SO -> DO), copying the lines."""
    c.need(DOC_PERM.get(to, 'accounting'))
    with tx() as cur:
        d = one(cur, "SELECT * FROM document WHERE id=%s AND company_id=%s", doc_id, c.cid)
        if not d: raise HTTPException(404)
        if to not in CONVERT.get(d['doc_type'], []): raise Rule(f"A {d['doc_type']} can't become a {to}.")
        if d['status'] != 'posted' or d['closed']: raise Rule('Only open, confirmed documents can be converted.')
        no = engine.next_no(cur, c.cid, to)
        n = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,customer_id,supplier_id,description,reference,source_doc_id,created_by,total,location_id)
                        VALUES (%s,%s,%s,current_date,%s,%s,%s,%s,%s,%s,%s,(SELECT id FROM stock_location WHERE id=%s AND active)) RETURNING id""",
                c.cid, to, no, d['customer_id'], d['supplier_id'], d['description'], d['reference'] or d['doc_no'], doc_id, c.user['id'], d['total'], d['location_id'])
        cur.execute("""INSERT INTO document_line(document_id,seq,item_id,description,qty,uom,uom_rate,unit_price,discount,amount,account_id)
                       SELECT %s,seq,item_id,description,qty,uom,uom_rate,unit_price,discount,amount,account_id FROM document_line WHERE document_id=%s""", (n['id'], doc_id))
        engine.audit(cur, c.cid, c.user['id'], 'document', n['id'], 'create', {'doc_no': no, 'from': d['doc_no']})
        return {'id': n['id'], 'doc_no': no}


@app.get('/api/payment-defaults/{doc_id}')
def payment_defaults(doc_id: int, c: Ctx = Depends(company)):
    """Everything needed to receive (or make) a payment for one invoice in a single step."""
    with tx() as cur:
        d = one(cur, """SELECT d.*, cu.name customer_name, cu.code customer_code, s.name supplier_name, s.code supplier_code
                        FROM document d LEFT JOIN customer cu ON cu.id=d.customer_id LEFT JOIN supplier s ON s.id=d.supplier_id
                        WHERE d.id=%s AND d.company_id=%s""", doc_id, c.cid)
        if not d: raise HTTPException(404)
        if d['doc_type'] not in ('IV', 'DN', 'PI') or d['status'] != 'posted': raise Rule('Payments are recorded against posted invoices.')
        cust = d['doc_type'] != 'PI'
        pay_type = 'OR' if cust else 'PV'
        c.need('receipts' if cust else 'accounting')
        col = 'customer_id' if cust else 'supplier_id'
        last = one(cur, f"""SELECT d.bank_account_id FROM document d JOIN account a ON a.id=d.bank_account_id
                            WHERE d.company_id=%s AND d.doc_type=%s AND d.status='posted' AND d.{col}=%s AND a.special IN ('BANK','CASH')
                            ORDER BY d.doc_date DESC, d.id DESC LIMIT 1""", c.cid, pay_type, d[col])
        bank = last['bank_account_id'] if last else engine.acct(cur, c.cid, 'BANK')
        others = [o for o in reports.open_items(cur, c.cid, 'customer' if cust else 'supplier', d[col]) if o['id'] != doc_id]
        bal = one(cur, f"SELECT coalesce(sum(g.debit-g.credit),0) b FROM gl_entry g WHERE g.account_id=(SELECT account_id FROM {'customer' if cust else 'supplier'} WHERE id=%s)", d[col])['b']
        return {'pay_type': pay_type, 'party': 'customer' if cust else 'supplier', 'party_id': d[col],
                'party_name': d['customer_name'] if cust else d['supplier_name'], 'party_code': d['customer_code'] if cust else d['supplier_code'],
                'invoice': {'id': d['id'], 'doc_no': d['doc_no'], 'doc_date': d['doc_date'], 'total': d['total'], 'outstanding': engine.outstanding(cur, doc_id)},
                'bank_account_id': bank, 'description': f"Payment for {d['doc_no']}", 'other_open': others,
                'party_balance': bal if cust else -bal}


@app.get('/api/open-items')
def open_items(party: str, party_id: int, c: Ctx = Depends(company)):
    c.need('receipts' if party == 'customer' else 'accounting')
    with tx() as cur:
        return reports.open_items(cur, c.cid, party, party_id)


class Alloc(BaseModel):
    from_doc_id: int
    to_doc_id: int
    amount: float


@app.post('/api/allocations')
def add_alloc(b: Alloc, c: Ctx = Depends(company)):
    c.need('receipts')
    with tx() as cur:
        if not one(cur, "SELECT 1 FROM document WHERE id=%s AND company_id=%s", b.from_doc_id, c.cid): raise HTTPException(404)
        engine.allocate(cur, b.from_doc_id, b.to_doc_id, b.amount, c.user['id'])
    return {'ok': True}


@app.delete('/api/allocations/{alloc_id}')
def del_alloc(alloc_id: int, c: Ctx = Depends(company)):
    c.need('receipts')
    with tx() as cur:
        a = one(cur, "DELETE FROM allocation WHERE id=%s AND company_id=%s RETURNING from_doc_id, to_doc_id, amount", alloc_id, c.cid)
        if not a: raise HTTPException(404)
        no = one(cur, "SELECT doc_no FROM document WHERE id=%s", a['to_doc_id'])['doc_no']
        engine.audit(cur, c.cid, c.user['id'], 'allocation', a['from_doc_id'], 'unmatch', {'to': no, 'amount': str(a['amount'])})
    return {'ok': True}


# ---------------- field-sales order requests ----------------
class ReqLine(BaseModel):
    item_id: int
    qty: float
    uom: Optional[str] = None
    uom_rate: float = 1
    unit_price: float


class ReqIn(BaseModel):
    customer_id: int
    note: Optional[str] = None
    lines: list[ReqLine]


def _req_lines(cur, rid, lines, keep_original):
    if keep_original:
        orig = {r['item_id']: r for r in all_(cur, "SELECT item_id, submitted_qty, submitted_price FROM order_request_line WHERE request_id=%s", rid)}
    cur.execute("DELETE FROM order_request_line WHERE request_id=%s", (rid,))
    total = Decimal(0)
    cid = one(cur, "SELECT company_id FROM order_request WHERE id=%s", rid)['company_id']
    for i, l in enumerate(lines):
        if not one(cur, "SELECT 1 FROM item WHERE id=%s AND company_id=%s", l.item_id, cid): raise Rule('That item belongs to another company.')
        if D(l.unit_price) < 0 or D(l.uom_rate) <= 0: raise Rule('Prices cannot be negative.')
        if l.qty <= 0: continue
        amt = r2(D(l.qty) * D(l.unit_price)); total += amt
        o = orig.get(l.item_id, {}) if keep_original else {'submitted_qty': l.qty, 'submitted_price': l.unit_price}
        cur.execute("""INSERT INTO order_request_line(request_id,seq,item_id,qty,uom,uom_rate,unit_price,amount,submitted_qty,submitted_price)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (rid, i + 1, l.item_id, l.qty, l.uom, l.uom_rate, l.unit_price, amt,
                       o.get('submitted_qty'), o.get('submitted_price')))
    if total == 0: raise Rule('Add at least one item.')
    cur.execute("UPDATE order_request SET total=%s WHERE id=%s", (total, rid))


@app.post('/api/requests')
def submit_request(b: ReqIn, c: Ctx = Depends(company)):
    c.need('requests')
    with tx() as cur:
        if not one(cur, "SELECT 1 FROM customer WHERE id=%s AND company_id=%s", b.customer_id, c.cid): raise Rule('That customer belongs to another company.')
        n = one(cur, "SELECT count(*)+1 n FROM order_request WHERE company_id=%s", c.cid)['n']
        r = one(cur, "INSERT INTO order_request(company_id,req_no,customer_id,salesperson_id,note) VALUES (%s,%s,%s,%s,%s) RETURNING id",
                c.cid, f'REQ-{n:05d}', b.customer_id, c.user['id'], b.note)
        _req_lines(cur, r['id'], b.lines, False)
        engine.audit(cur, c.cid, c.user['id'], 'request', r['id'], 'submit', {'req_no': f'REQ-{n:05d}'})
        return {'id': r['id'], 'req_no': f'REQ-{n:05d}'}


@app.get('/api/requests')
def list_requests(status: str = '', c: Ctx = Depends(company)):
    mine = c.role == 'field_sales'
    if not mine: c.need('sales')
    with tx() as cur:
        return all_(cur, f"""SELECT r.id, r.req_no, r.status, r.submitted_at, r.reviewed_at, r.total, r.note, r.review_note,
                    cu.name customer, u.full_name salesperson, rv.full_name reviewer, so.doc_no sales_order_no, r.sales_order_id,
                    (SELECT count(*) FROM order_request_line l WHERE l.request_id=r.id) lines,
                    (SELECT bool_or(l.qty IS DISTINCT FROM l.submitted_qty OR l.unit_price IS DISTINCT FROM l.submitted_price OR l.submitted_qty IS NULL)
                       FROM order_request_line l WHERE l.request_id=r.id) edited
                    FROM order_request r JOIN customer cu ON cu.id=r.customer_id JOIN app_user u ON u.id=r.salesperson_id
                    LEFT JOIN app_user rv ON rv.id=r.reviewed_by LEFT JOIN document so ON so.id=r.sales_order_id
                    WHERE r.company_id=%s {"AND r.salesperson_id=%s" if mine else "AND %s IS NOT NULL"}
                    {"AND r.status=%s" if status else "AND %s=''"} ORDER BY r.submitted_at DESC LIMIT 300""",
                    c.cid, c.user['id'] if mine else 0, status)


@app.get('/api/requests/{rid}')
def get_request(rid: int, c: Ctx = Depends(company)):
    if c.role != 'field_sales': c.need('sales')
    with tx() as cur:
        r = one(cur, f"""SELECT r.*, cu.name customer, cu.code customer_code, cu.credit_limit, {_bal_sql('cu')} customer_balance,
                         u.full_name salesperson, rv.full_name reviewer, so.doc_no sales_order_no
                         FROM order_request r JOIN customer cu ON cu.id=r.customer_id JOIN app_user u ON u.id=r.salesperson_id
                         LEFT JOIN app_user rv ON rv.id=r.reviewed_by LEFT JOIN document so ON so.id=r.sales_order_id
                         WHERE r.id=%s AND r.company_id=%s""", rid, c.cid)
        if not r: raise HTTPException(404)
        if c.role == 'field_sales' and r['salesperson_id'] != c.user['id']: raise HTTPException(403)
        r['lines'] = all_(cur, """SELECT l.*, i.code item_code, i.description, i.qty_on_hand, i.base_uom FROM order_request_line l
                                  JOIN item i ON i.id=l.item_id WHERE request_id=%s ORDER BY seq""", rid)
        r['history'] = all_(cur, """SELECT l.at, l.action, l.detail, u.full_name FROM audit_log l LEFT JOIN app_user u ON u.id=l.user_id
                                    WHERE l.entity='request' AND l.entity_id=%s AND l.company_id=%s ORDER BY l.at""", rid, c.cid)
        return r


class Review(BaseModel):
    lines: Optional[list[ReqLine]] = None
    review_note: Optional[str] = None


@app.put('/api/requests/{rid}')
def edit_request(rid: int, b: Review, c: Ctx = Depends(company)):
    c.need('sales')
    with tx() as cur:
        r = one(cur, "SELECT status FROM order_request WHERE id=%s AND company_id=%s FOR UPDATE", rid, c.cid)
        if not r: raise HTTPException(404)
        if r['status'] != 'submitted': raise Rule('This request has already been reviewed.')
        before = all_(cur, "SELECT item_id, qty, unit_price FROM order_request_line WHERE request_id=%s", rid)
        if b.lines is not None: _req_lines(cur, rid, b.lines, True)
        after = all_(cur, "SELECT item_id, qty, unit_price FROM order_request_line WHERE request_id=%s", rid)
        engine.audit(cur, c.cid, c.user['id'], 'request', rid, 'edit', {'before': before, 'after': after, 'note': b.review_note})
    return {'ok': True}


@app.post('/api/requests/{rid}/approve')
def approve(rid: int, b: Review, c: Ctx = Depends(company)):
    c.need('sales')
    if c.role not in ('admin', 'bookkeeper'): raise HTTPException(403, 'Only an admin can approve orders.')
    with tx() as cur:
        r = one(cur, "SELECT * FROM order_request WHERE id=%s AND company_id=%s FOR UPDATE", rid, c.cid)
        if not r: raise HTTPException(404)
        if r['status'] != 'submitted': raise Rule('This request has already been reviewed.')
        if b.lines is not None: _req_lines(cur, rid, b.lines, True)
        no = engine.next_no(cur, c.cid, 'SO')
        so = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,customer_id,description,reference,created_by)
                         VALUES (%s,'SO',%s,current_date,%s,%s,%s,%s) RETURNING id""", c.cid, no, r['customer_id'], r['note'], r['req_no'], c.user['id'])
        cur.execute("""INSERT INTO document_line(document_id,seq,item_id,description,qty,uom,uom_rate,unit_price,amount)
                       SELECT %s, l.seq, l.item_id, i.description, l.qty, l.uom, l.uom_rate, l.unit_price, l.amount
                       FROM order_request_line l JOIN item i ON i.id=l.item_id WHERE l.request_id=%s""", (so['id'], rid))
        engine.post(cur, so['id'], c.user['id'])
        cur.execute("""UPDATE order_request SET status='approved', reviewed_by=%s, reviewed_at=now(), review_note=%s, sales_order_id=%s
                       WHERE id=%s""", (c.user['id'], b.review_note, so['id'], rid))
        engine.audit(cur, c.cid, c.user['id'], 'request', rid, 'approve', {'sales_order': no, 'note': b.review_note})
        return {'sales_order_id': so['id'], 'doc_no': no}


@app.post('/api/requests/{rid}/reject')
def reject(rid: int, b: Review, c: Ctx = Depends(company)):
    c.need('sales')
    if c.role not in ('admin', 'bookkeeper'): raise HTTPException(403, 'Only an admin can reject orders.')
    if not (b.review_note or '').strip(): raise Rule('Give the salesperson a reason.')
    with tx() as cur:
        r = one(cur, "SELECT status FROM order_request WHERE id=%s AND company_id=%s FOR UPDATE", rid, c.cid)
        if not r: raise HTTPException(404)
        if r['status'] != 'submitted': raise Rule('This request has already been reviewed.')
        cur.execute("UPDATE order_request SET status='rejected', reviewed_by=%s, reviewed_at=now(), review_note=%s WHERE id=%s",
                    (c.user['id'], b.review_note, rid))
        engine.audit(cur, c.cid, c.user['id'], 'request', rid, 'reject', {'note': b.review_note})
    return {'ok': True}


# ---------------- POS till (modelled on SQL-POS) ----------------
def _ensure_paytypes(cur, cid):
    """Default payment types, as in Mustawa's SQL-POS: Cash, Credit Card, DuitNow, BIBD Online, Baiduri Online."""
    if one(cur, "SELECT 1 FROM pos_paytype WHERE company_id=%s LIMIT 1", cid): return
    cash, bank = engine.acct(cur, cid, 'CASH'), engine.acct(cur, cid, 'BANK')
    acc = lambda words: next((r['id'] for r in all_(cur, "SELECT id, name FROM account WHERE company_id=%s AND type='asset'", cid)
                              if any(w in r['name'].upper() for w in words) and 'CASH' not in r['name'].upper()), bank)
    for i, (code, name, kind, account) in enumerate([('CASH', 'Cash', 'cash', cash), ('CARD', 'Credit Card', 'card', bank),
                                                     ('DUITNOW', 'DuitNow', 'online', bank), ('BIBD', 'BIBD Online', 'online', acc(['BIBD'])),
                                                     ('BAIDURI', 'Baiduri Online', 'online', acc(['BAIDURI']))]):
        # the till's first few requests arrive together and may all get here: the first one wins, the rest change nothing
        cur.execute("""INSERT INTO pos_paytype(company_id,code,name,kind,account_id,sort) VALUES (%s,%s,%s,%s,%s,%s)
                       ON CONFLICT (company_id, code) DO NOTHING""", (cid, code, name, kind, account, i))


def pos_ctx(c: Ctx = Depends(company)) -> Ctx:
    """Till access: cashier, counter sales or owner, and only for the owner's till company (their only one, usually)."""
    c.need('pos') if c.role == 'cashier' else c.need('sales')
    with tx() as cur:
        till = one(cur, "SELECT id, name FROM company WHERE owner_id=%s ORDER BY code=%s DESC, id LIMIT 1", c.boss, POS_COMPANY)
        if c.cid != till['id']:
            raise HTTPException(400, f"The till runs for {till['name']} only.")
        _ensure_paytypes(cur, c.cid)
    return c


@app.get('/api/pos/paytypes')
def pos_paytypes(c: Ctx = Depends(pos_ctx)):
    with tx() as cur:
        return all_(cur, "SELECT id, code, name, kind FROM pos_paytype WHERE company_id=%s AND active ORDER BY sort, id", c.cid)


def _open_shift(cur, c):
    return one(cur, "SELECT * FROM pos_shift WHERE company_id=%s AND user_id=%s AND closed_at IS NULL", c.cid, c.user['id'])


def _shift_summary(cur, shift):
    pays = all_(cur, """SELECT t.code, t.name, t.kind, count(DISTINCT p.document_id) n, coalesce(sum(p.amount),0) total
                        FROM pos_paytype t LEFT JOIN document_payment p ON p.paytype_id=t.id
                          AND p.document_id IN (SELECT id FROM document WHERE shift_id=%s AND status='posted')
                        WHERE t.company_id=%s GROUP BY t.id ORDER BY t.sort, t.id""", shift['id'], shift['company_id'])
    by = {p['code']: {'name': p['name'], 'kind': p['kind'], 'count': p['n'], 'total': r2(p['total'])} for p in pays}
    sales = one(cur, "SELECT count(*) n, coalesce(sum(total),0) t, coalesce(sum((SELECT sum(discount) FROM document_line l WHERE l.document_id=d.id)),0) disc FROM document d WHERE shift_id=%s AND status='posted' AND doc_type='CS'", shift['id'])
    voids = one(cur, "SELECT count(*) n, coalesce(sum(total),0) t FROM document WHERE shift_id=%s AND status='cancelled'", shift['id'])
    moves = all_(cur, "SELECT m.kind, m.amount, m.reason, m.created_at, d.doc_no FROM pos_cash_move m LEFT JOIN document d ON d.id=m.document_id WHERE m.shift_id=%s ORDER BY m.id", shift['id'])
    cash_in = r2(sum((D(m['amount']) for m in moves if m['kind'] == 'in'), Decimal(0)))
    cash_out = r2(sum((D(m['amount']) for m in moves if m['kind'] == 'out'), Decimal(0)))
    cash_sales = r2(sum((v['total'] for v in by.values() if v['kind'] == 'cash'), Decimal(0)))
    expected = r2(D(shift['opening_float']) + cash_sales + cash_in - cash_out)
    out = {**shift, 'by_paytype': by, 'sales': sales['n'], 'gross': r2(sales['t']), 'discounts': r2(sales['disc']),
           'voids': voids['n'], 'voided_total': r2(voids['t']), 'cash_sales': cash_sales, 'cash_in': cash_in, 'cash_out': cash_out,
           'cash_moves': moves, 'expected_cash': shift['expected_cash'] if shift['closed_at'] else expected,
           'counter': 'C1'}
    if shift['closed_at']: out['difference'] = r2(D(shift['counted_cash']) - D(shift['expected_cash']))
    out['cashier'] = one(cur, "SELECT full_name FROM app_user WHERE id=%s", shift['user_id'])['full_name']
    out['company'] = one(cur, "SELECT name FROM company WHERE id=%s", shift['company_id'])['name']
    out['location'] = (one(cur, "SELECT name FROM stock_location WHERE id=%s", shift['location_id']) or {}).get('name')
    return out


@app.get('/api/pos/shift')
def pos_shift(c: Ctx = Depends(pos_ctx)):
    """The signed-in cashier's open counter with running totals, or null when the counter is closed."""
    with tx() as cur:
        s = _open_shift(cur, c)
        engine.default_location(cur, c.cid)
        places = all_(cur, "SELECT id, name FROM stock_location WHERE company_id=%s AND active ORDER BY is_till DESC, is_default DESC, upper(name)", c.cid)
        return {'shift': _shift_summary(cur, s) if s else None, 'locations': places,        # the till's own place first
                'default_float': one(cur, "SELECT pos_default_float f FROM company WHERE id=%s", c.cid)['f']}


class ShiftOpen(BaseModel):
    opening_float: float = 0
    save_default: bool = False
    location_id: Optional[int] = None        # the stock this counter sells from (none = the till's usual place)


@app.post('/api/pos/shift/open')
def pos_shift_open(b: ShiftOpen, c: Ctx = Depends(pos_ctx)):
    if b.opening_float < 0: raise Rule('The opening balance cannot be negative.')
    with tx() as cur:
        if _open_shift(cur, c): raise Rule('Your counter is already open. Close it first.')
        loc = b.location_id or (one(cur, "SELECT id FROM stock_location WHERE company_id=%s AND is_till", c.cid) or {}).get('id') or engine.default_location(cur, c.cid)
        if not one(cur, "SELECT 1 FROM stock_location WHERE id=%s AND company_id=%s AND active FOR SHARE", loc, c.cid): raise Rule('That stock location is not available. Choose another.')
        n = one(cur, "SELECT count(*)+1 n FROM pos_shift WHERE company_id=%s", c.cid)['n']
        s = one(cur, "INSERT INTO pos_shift(company_id,user_id,shift_no,opening_float,location_id) VALUES (%s,%s,%s,%s,%s) RETURNING *",
                c.cid, c.user['id'], f"C1-{datetime.date.today().isoformat()}-{n:03d}", r2(b.opening_float), loc)
        if b.save_default: cur.execute("UPDATE company SET pos_default_float=%s WHERE id=%s", (r2(b.opening_float), c.cid))
        engine.audit(cur, c.cid, c.user['id'], 'pos_shift', s['id'], 'open', {'float': str(b.opening_float)})
        return {'shift': _shift_summary(cur, s)}


class CashMove(BaseModel):
    kind: str            # in | out
    amount: float
    reason: str
    target: str = 'bank'  # bank: from/to the bank; expense: petty-cash expense (out only)


@app.post('/api/pos/cash')
def pos_cash(b: CashMove, c: Ctx = Depends(pos_ctx)):
    """Cash In / Cash Out of the drawer during a shift (SQL-POS 'Cash In' / 'Cash Out'), posted to the ledger."""
    if b.kind not in ('in', 'out'): raise Rule('Choose Cash In or Cash Out.')
    if b.amount <= 0: raise Rule('Enter an amount greater than zero.')
    if not b.reason.strip(): raise Rule('Give a reason.')
    with tx() as cur:
        s = _open_shift(cur, c)
        if not s: raise Rule('Open the counter first.')
        if b.kind == 'out' and D(b.amount) > D(_shift_summary(cur, s)['expected_cash']): raise Rule('There is not that much cash in the drawer.')
        cash = engine.acct(cur, c.cid, 'CASH')
        other = engine.acct(cur, c.cid, 'PURCHASES') if (b.kind == 'out' and b.target == 'expense') else engine.acct(cur, c.cid, 'BANK')
        no = engine.next_no(cur, c.cid, 'JE')
        d = one(cur, "INSERT INTO document(company_id,doc_type,doc_no,doc_date,description,reference,created_by,shift_id) VALUES (%s,'JE',%s,current_date,%s,%s,%s,%s) RETURNING id",
                c.cid, no, f"POS cash {b.kind}: {b.reason}", s['shift_no'], c.user['id'], s['id'])
        dr, cr = (cash, other) if b.kind == 'in' else (other, cash)
        cur.execute("INSERT INTO document_line(document_id,seq,account_id,debit,credit,description) VALUES (%s,1,%s,%s,0,%s),(%s,2,%s,0,%s,%s)",
                    (d['id'], dr, r2(b.amount), b.reason, d['id'], cr, r2(b.amount), b.reason))
        engine.post(cur, d['id'], c.user['id'])
        cur.execute("INSERT INTO pos_cash_move(company_id,shift_id,user_id,kind,amount,reason,document_id) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (c.cid, s['id'], c.user['id'], b.kind, r2(b.amount), b.reason.strip(), d['id']))
        return {'shift': _shift_summary(cur, _open_shift(cur, c))}


class ShiftClose(BaseModel):
    counted_cash: float
    note: Optional[str] = None


@app.post('/api/pos/shift/close')
def pos_shift_close(b: ShiftClose, c: Ctx = Depends(pos_ctx)):
    """Close Counter with the cash counted in the drawer; returns the counter closing (Z) report."""
    if b.counted_cash < 0: raise Rule('Counted cash cannot be negative.')
    with tx() as cur:
        s = _open_shift(cur, c)
        if not s: raise Rule('The counter is not open.')
        expected = _shift_summary(cur, s)['expected_cash']
        diff = r2(D(b.counted_cash) - D(expected))
        if diff != 0 and not (b.note or '').strip(): raise Rule(f'The drawer is {"over" if diff > 0 else "short"} by {abs(diff)}. Add a note to explain.')
        cur.execute("UPDATE pos_shift SET closed_at=now(), expected_cash=%s, counted_cash=%s, note=%s WHERE id=%s",
                    (expected, r2(b.counted_cash), b.note, s['id']))
        engine.audit(cur, c.cid, c.user['id'], 'pos_shift', s['id'], 'close', {'expected': str(expected), 'counted': str(b.counted_cash)})
        return _shift_summary(cur, one(cur, "SELECT * FROM pos_shift WHERE id=%s", s['id']))


@app.get('/api/pos/shifts')
def pos_shifts(c: Ctx = Depends(company)):
    """Office view: every counter session with its cash count."""
    c.need('accounting')
    with tx() as cur:
        return [_shift_summary(cur, s) for s in all_(cur, "SELECT * FROM pos_shift WHERE company_id=%s ORDER BY id DESC LIMIT 200", c.cid)]


class PosLine(BaseModel):
    item_id: int
    qty: float
    uom: Optional[str] = None
    discount: float = 0                 # amount off this line
    unit_price: Optional[float] = None  # PRICE override (supervisors only)


class PosPay(BaseModel):
    paytype_id: int
    amount: float
    reference: Optional[str] = None


class PosSale(BaseModel):
    lines: list[PosLine]
    payments: list[PosPay]
    tendered: Optional[float] = None   # cash handed over (for the cash part)
    customer_id: Optional[int] = None


def _pos_price(cur, cid, item_id, uom):
    it = one(cur, "SELECT id, code, description, base_uom, sell_price FROM item WHERE id=%s AND company_id=%s AND active", item_id, cid)
    if not it: raise Rule('That item is not available in this shop.')
    u = one(cur, "SELECT uom, rate, price FROM item_uom WHERE item_id=%s AND uom=%s", item_id, uom or it['base_uom'])
    if u: return it, u['uom'], D(u['rate']), D(u['price'] if u['price'] is not None else it['sell_price'])
    return it, it['base_uom'], Decimal(1), D(it['sell_price'])


@app.post('/api/pos/sale')
def pos_sale(b: PosSale, c: Ctx = Depends(pos_ctx)):
    """Ring up a till sale in the open counter, paid with up to 3 payment types (as SQL-POS allows)."""
    if not b.lines: raise Rule('The bill is empty.')
    if not b.payments: raise Rule('Choose how the customer pays.')
    if len(b.payments) > 3: raise Rule('A bill can be split over at most 3 payment types.')
    sup = c.role != 'cashier'
    with tx() as cur:
        shift = _open_shift(cur, c)
        if not shift: raise Rule('Open the counter before selling.')
        if b.customer_id and not one(cur, "SELECT 1 FROM customer WHERE id=%s AND company_id=%s", b.customer_id, c.cid): raise Rule('Unknown customer.')
        priced, total = [], Decimal(0)
        for l in b.lines:
            if l.qty <= 0: raise Rule('Quantities must be greater than zero.')
            if l.qty > 100000: raise Rule('A quantity is far too large; check what was scanned.')
            it, uom, rate, price = _pos_price(cur, c.cid, l.item_id, l.uom)
            if l.unit_price is not None and D(l.unit_price) != price:
                if not sup: raise Rule('Changing a price needs a supervisor.')
                price = D(l.unit_price)
            if l.discount and not sup: raise Rule('Discounts need a supervisor.')
            if price <= 0: raise Rule(f"{it['code']} has no selling price. Ask the office to set one before selling it.")
            amt = r2(D(l.qty) * price - D(l.discount))
            if amt < 0 or l.discount < 0: raise Rule('Discount is more than the line amount.')
            priced.append((it, uom, rate, price, l, amt)); total += amt
        total = r2(total)
        types = {t['id']: t for t in all_(cur, "SELECT * FROM pos_paytype WHERE company_id=%s AND active", c.cid)}
        if any(p.paytype_id not in types for p in b.payments): raise Rule('Unknown payment type.')
        if any(p.amount <= 0 for p in b.payments): raise Rule('Payment amounts must be greater than zero.')
        paid = r2(sum(D(p.amount) for p in b.payments))
        cash_part = r2(sum((D(p.amount) for p in b.payments if types[p.paytype_id]['kind'] == 'cash'), Decimal(0)))
        if paid != total: raise Rule(f'Payments ({paid}) must add up to the bill ({total}).')
        tendered = r2(b.tendered) if b.tendered is not None else cash_part
        if cash_part and tendered < cash_part: raise Rule(f'Cash given ({tendered}) is less than the cash due ({cash_part}).')
        first = types[b.payments[0].paytype_id]
        no = engine.next_no(cur, c.cid, 'CS')
        d = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,customer_id,bank_account_id,description,reference,created_by,pay_method,tendered,shift_id,location_id)
                        VALUES (%s,'CS',%s,current_date,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""",
                c.cid, no, b.customer_id, first['account_id'], f"POS sale ({shift['shift_no']})", b.payments[0].reference, c.user['id'],
                ' + '.join(types[p.paytype_id]['name'] for p in b.payments), tendered, shift['id'], shift['location_id'])
        for i, (it, uom, rate, price, l, amt) in enumerate(priced):
            cur.execute("""INSERT INTO document_line(document_id,seq,item_id,description,qty,uom,uom_rate,unit_price,discount,amount)
                           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""", (d['id'], i + 1, it['id'], it['description'], l.qty, uom, rate, price, l.discount, amt))
        for p in b.payments:
            cur.execute("INSERT INTO document_payment(document_id,paytype_id,amount,reference) VALUES (%s,%s,%s,%s)", (d['id'], p.paytype_id, r2(p.amount), p.reference))
        cur.execute("UPDATE document SET total=%s WHERE id=%s", (total, d['id']))
        engine.post(cur, d['id'], c.user['id'])
        return _receipt(cur, d['id'])


def _receipt(cur, doc_id):
    d = one(cur, """SELECT d.id, d.doc_no, d.posted_at, d.total, d.pay_method, d.tendered, d.status, co.name company,
                    co.currency_symbol, u.full_name cashier, cu.name customer, sh.shift_no
                    FROM document d JOIN company co ON co.id=d.company_id LEFT JOIN app_user u ON u.id=d.created_by
                    LEFT JOIN customer cu ON cu.id=d.customer_id LEFT JOIN pos_shift sh ON sh.id=d.shift_id WHERE d.id=%s""", doc_id)
    d['lines'] = all_(cur, "SELECT l.description, i.code, l.qty, l.uom, l.unit_price, l.discount, l.amount FROM document_line l JOIN item i ON i.id=l.item_id WHERE document_id=%s ORDER BY seq", doc_id)
    d['payments'] = all_(cur, "SELECT t.name, t.kind, p.amount, p.reference FROM document_payment p JOIN pos_paytype t ON t.id=p.paytype_id WHERE p.document_id=%s ORDER BY p.id", doc_id)
    cash = sum((D(p['amount']) for p in d['payments'] if p['kind'] == 'cash'), Decimal(0))
    d['discount'] = r2(sum((D(l['discount']) for l in d['lines']), Decimal(0)))
    d['change'] = r2(D(d['tendered']) - cash) if cash else Decimal(0)
    return d


@app.get('/api/pos/receipt/{doc_id}')
def pos_receipt(doc_id: int, c: Ctx = Depends(pos_ctx)):
    with tx() as cur:
        if not one(cur, "SELECT 1 FROM document WHERE id=%s AND company_id=%s AND doc_type='CS'", doc_id, c.cid): raise HTTPException(404)
        return _receipt(cur, doc_id)


@app.get('/api/pos/today')
def pos_today(c: Ctx = Depends(pos_ctx)):
    """Bills in the cashier's open counter (Check Sales History / reprint / void)."""
    with tx() as cur:
        s = _open_shift(cur, c)
        if not s: return {'sales': [], 'count': 0, 'grand_total': 0}
        sales = all_(cur, """SELECT d.id, d.doc_no, d.posted_at, d.total, d.pay_method, d.status,
                             (SELECT count(*) FROM document_line l WHERE l.document_id=d.id) items
                             FROM document d WHERE d.shift_id=%s AND d.doc_type='CS' ORDER BY d.id DESC""", s['id'])
        sm = _shift_summary(cur, s)
        return {'sales': sales, 'count': sm['sales'], 'grand_total': sm['gross']}


@app.post('/api/pos/void/{doc_id}')
def pos_void(doc_id: int, c: Ctx = Depends(pos_ctx)):
    """Void Bill: a cashier can void their own bills from the open counter; supervisors can void any till bill."""
    with tx() as cur:
        d = one(cur, "SELECT * FROM document WHERE id=%s AND company_id=%s AND doc_type='CS'", doc_id, c.cid)
        if not d: raise HTTPException(404)
        if c.role == 'cashier':
            s = _open_shift(cur, c)
            if d['created_by'] != c.user['id'] or not s or d['shift_id'] != s['id']:
                raise HTTPException(403, 'You can only void your own bills from this counter session.')
        engine.cancel(cur, doc_id, c.user['id'])
    return {'ok': True}


# ---------------- accounting admin ----------------
class Lock(BaseModel):
    locked_until: Optional[datetime.date]


@app.put('/api/company/lock')
def lock(b: Lock, c: Ctx = Depends(company)):
    c.need('accounting')
    with tx() as cur:
        cur.execute("UPDATE company SET locked_until=%s WHERE id=%s", (b.locked_until, c.cid))
        engine.audit(cur, c.cid, c.user['id'], 'company', c.cid, 'lock', {'until': b.locked_until})
    return {'ok': True}


class Settings(BaseModel):
    currency_symbol: str


@app.put('/api/company/settings')
def settings(b: Settings, c: Ctx = Depends(company)):
    c.need('accounting')
    with tx() as cur:
        was = one(cur, "SELECT currency_symbol FROM company WHERE id=%s", c.cid)['currency_symbol']; now = b.currency_symbol.strip()[:6]
        cur.execute("UPDATE company SET currency_symbol=%s WHERE id=%s", (now, c.cid))
        if now != was: engine.audit(cur, c.cid, c.user['id'], 'company', c.cid, 'currency', {'from': was, 'to': now})
    return {'ok': True}


# ---------------- company setup (New Company Setup wizard, like Peachtree) ----------------
PROFILE = ('name', 'business_type', 'reg_no', 'tax_no', 'address1', 'address2', 'city', 'district', 'postcode', 'country',
           'phone', 'fax', 'email', 'website', 'posting_method', 'fiscal_year_start', 'currency_symbol',
           'cust_terms_days', 'cust_credit_limit', 'supp_terms_days')
BUSINESS_TYPES = ['Sdn Bhd (private limited)', 'Bhd (public limited)', 'Sole proprietorship', 'Partnership', 'Enterprise', 'Branch of foreign company']


class CompanyProfile(BaseModel):
    name: str
    business_type: str = BUSINESS_TYPES[0]
    reg_no: Optional[str] = None
    tax_no: Optional[str] = None
    address1: Optional[str] = None
    address2: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    postcode: Optional[str] = None
    country: str = 'Brunei Darussalam'
    phone: Optional[str] = None
    fax: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    posting_method: str = 'real_time'
    fiscal_year_start: int = 1
    currency_symbol: str = 'B$'
    cust_terms_days: int = 30
    cust_credit_limit: float = 5000
    supp_terms_days: int = 30


class NewCompany(CompanyProfile):
    code: Optional[str] = None
    chart_method: str = 'industry'        # industry | copy | build
    industry: Optional[str] = 'retail'
    copy_from: Optional[int] = None
    accounting_method: str = 'accrual'
    first_period: Optional[datetime.date] = None
    lock_before_first_period: bool = True


def _check_profile(b: CompanyProfile):
    if not b.name.strip(): raise Rule('Enter the company name.')
    if b.posting_method not in ('real_time', 'batch'): raise Rule('Posting method must be real time or batch.')
    if not 1 <= b.fiscal_year_start <= 12: raise Rule('Choose the month the financial year starts.')
    if min(b.cust_terms_days, b.supp_terms_days) < 0 or b.cust_credit_limit < 0: raise Rule('Payment terms and credit limit cannot be negative.')
    if not b.currency_symbol.strip(): raise Rule('Enter a currency symbol, for example B$.')
    if b.email and '@' not in b.email: raise Rule('That email address does not look right.')


def _profile_values(b: CompanyProfile):
    v = {k: getattr(b, k) for k in PROFILE}
    v = {k: (x.strip() or None) if isinstance(x, str) and k not in ('name', 'currency_symbol', 'country', 'business_type', 'posting_method') else x for k, x in v.items()}
    v['name'] = b.name.strip(); v['currency_symbol'] = b.currency_symbol.strip()[:6]
    return v


def _no_users(cur):
    return not one(cur, "SELECT 1 FROM app_user LIMIT 1")


# Setting up a company needs no sign-in: it creates the company's own owner login. So whoever does it must know a code that only
# the person running the server has (MSB_SETUP_CODE). Without this, anyone on the internet could create companies here.
SETUP_CODE = os.environ.get('MSB_SETUP_CODE', '').strip()


def _on_this_pc(request: Request):
    """The app running on someone's own PC, opened in a browser on that PC (never true on Vercel or behind a proxy)."""
    h = request.headers
    return not os.environ.get('VERCEL') and not h.get('x-forwarded-for') and not h.get('x-real-ip') and \
        bool(request.client) and request.client.host in ('127.0.0.1', '::1')


def _code_needed(request: Request):
    return bool(SETUP_CODE) or not _on_this_pc(request)


def _setup_gate(request: Request, only_empty=True):
    """Runs before anything else on the endpoints that need no sign-in but create or load a company: refuse a set-up system
    (loading a backup or the sample), then check the setup code."""
    ensure_schema()
    ip = client_ip(request)
    with tx() as cur:
        if only_empty and not _no_users(cur): raise HTTPException(409, 'This system is already set up. Sign in instead.')
        if not _code_needed(request): return
        if len(SETUP_CODE) < 16:
            raise HTTPException(403, 'Setup is locked. Add a setting called MSB_SETUP_CODE on the server (at least 16 characters; on Vercel: '
                                     'Settings > Environment Variables, then redeploy), and enter the same code here.')
        misses = one(cur, "SELECT count(*) n FROM login_attempt WHERE username='(setup code)' AND ip IS NOT DISTINCT FROM %s AND NOT ok AND at > now() - interval '15 minutes'", ip)['n']
        ok = misses < 10 and hmac.compare_digest(request.headers.get('x-setup-code', '').strip().encode(), SETUP_CODE.encode())
        if misses < 10: cur.execute("INSERT INTO login_attempt(username, ip, ok) VALUES ('(setup code)',%s,%s)", (ip, ok))
    if misses >= 10: raise HTTPException(429, 'Too many wrong setup codes. Wait 15 minutes and try again.')
    if not ok: raise HTTPException(403, 'Wrong setup code. It is the MSB_SETUP_CODE setting on the server.')


@app.get('/api/start/companies', dependencies=[Depends(visitor)])
def start_companies():
    """Start screen, "Open an existing company": the companies to choose from before signing in (names only)."""
    ensure_schema()
    with tx() as cur:
        return all_(cur, "SELECT id, code, name FROM company ORDER BY name")


@app.get('/api/setup/status', dependencies=[Depends(visitor)])
def setup_status(request: Request):
    """No sign-in needed: tells the pages whether this is a brand-new system (no logins yet), so they show the setup wizard."""
    ensure_schema()
    with tx() as cur:
        first = _no_users(cur)
    return {'first_run': first, 'code_needed': _code_needed(request)}


@app.post('/api/setup/unlock')
def setup_unlock(request: Request):
    """Start screen: check the setup code before going on (every endpoint that needs it checks it again itself)."""
    _setup_gate(request, only_empty=False)
    return {'ok': True}


@app.get('/api/setup/options', dependencies=[Depends(visitor)])
def setup_options(request: Request):
    """Wizard choices (charts, business types). No sign-in: the wizard creates the owner's login at the end. An owner who is
    signed in and adds a company can also copy the chart of one of their own companies."""
    import charts
    try: c = signed_in(request, None)
    except HTTPException: c = None
    comps = []
    if c and c.role == 'admin' and not c.must_change and not _mfa_missing(c):
        with tx() as cur: comps = all_(cur, "SELECT id, name FROM company WHERE owner_id=%s ORDER BY id", c.boss)
    return {'templates': charts.templates(), 'methods': charts.METHODS, 'business_types': BUSINESS_TYPES, 'companies': comps,
            'essential': [{'code': a, 'name': n, 'type': t} for a, n, t, _ in charts.CORE]}


@app.post('/api/companies')
def create_company(b: NewCompany, c: Ctx = Depends(ctx)):
    """A signed-in owner sets up another company of their own (they are its owner too), or their first after deleting the last one."""
    if c.role != 'admin': raise HTTPException(403, 'Only an owner can set up a new company.')
    with tx() as cur:
        return _create_company(cur, b, c.user['id'])


def _create_company(cur, b: NewCompany, user_id):
    """user_id: its owner. Every company has exactly one."""
    import charts
    _check_profile(b)
    if b.accounting_method != 'accrual':
        raise Rule('MSB Ledger keeps accrual books (like SQL Account): income when invoiced, expenses when billed.')
    if True:
        if one(cur, "SELECT 1 FROM company WHERE lower(name)=lower(%s)", b.name.strip()): raise Rule('A company with that name already exists.')
        base = re.sub(r'[^A-Z0-9]', '', (b.code or b.name.split()[0]).upper())[:10] or 'COMPANY'
        code, n = base, 1
        while one(cur, "SELECT 1 FROM company WHERE code=%s", code):
            n += 1; code = f'{base[:8]}{n}'
        v = _profile_values(b)
        first = b.first_period.replace(day=1) if b.first_period else datetime.date.today().replace(day=1)
        cols = list(v) + ['owner_id', 'code', 'industry', 'accounting_method', 'first_period', 'locked_until', 'source_system', 'imported_at']
        vals = list(v.values()) + [user_id, code, b.industry if b.chart_method == 'industry' else None, 'accrual', first,
                                   first - datetime.timedelta(days=1) if b.lock_before_first_period else None, 'Set up in MSB Ledger', None]
        cid = one(cur, f"INSERT INTO company({','.join(cols)}) VALUES ({','.join(['%s'] * len(cols))}) RETURNING id", *vals)['id']
        if b.chart_method == 'industry':
            if b.industry not in charts.INDUSTRY: raise Rule('Choose a type of business for the chart of accounts.')
            rows = charts.chart(b.industry)
        elif b.chart_method == 'copy':
            src = one(cur, "SELECT id FROM company WHERE id=%s AND owner_id=%s", b.copy_from or 0, user_id)
            if not src: raise Rule('Choose the company to copy the chart of accounts from.')
            rows = [(a['code'], a['name'], a['type'], a['special']) for a in all_(cur, """SELECT code, name, type, special FROM account
                    WHERE company_id=%s AND active AND parent_id IS NULL AND coalesce(special,'') NOT IN ('CUSTOMER','SUPPLIER','DUE_SISTER') ORDER BY code""", src['id'])]
        elif b.chart_method == 'build':
            rows = list(charts.CORE)
        else:
            raise Rule('Choose how to set up the chart of accounts.')
        have_codes, have_special = {r[0] for r in rows}, {r[3] for r in rows if r[3]}
        for code_, name_, type_, sp in charts.CORE:       # a copied chart may lack an account the posting engine needs
            if sp and sp not in have_special:
                while code_ in have_codes: code_ = str(int(code_) + 1)
                rows.append((code_, name_, type_, sp)); have_codes.add(code_)
        for code_, name_, type_, sp in rows:
            cur.execute("INSERT INTO account(company_id,code,name,type,special) VALUES (%s,%s,%s,%s,%s)", (cid, code_, name_, type_, sp))
        engine.audit(cur, cid, user_id, 'company', cid, 'create', {'chart': b.chart_method, 'industry': b.industry, 'accounts': len(rows)})
    return {'id': cid, 'code': code, 'accounts': len(rows)}


def _handout(rows):
    """Generated logins as shown once to the person setting up: (username, role, password) -> who, where, password."""
    return [{'username': u, 'role': ROLE_NAMES[role], 'page': '/' + next(p for p, roles in PORTALS.items() if role in roles), 'password': pw} for u, role, pw in rows]


STAFF_LOGINS = [('books', 'Bookkeeper', 'bookkeeper'), ('counter', 'Counter Sales', 'sales'), ('store', 'Storekeeper', 'store'),
                ('ali', 'Ali (Field Sales)', 'field_sales'), ('siti', 'Siti (Field Sales)', 'field_sales'), ('till1', 'Nur (Cashier)', 'cashier')]


def _free_username(cur, base):
    name, n = base, 2
    while one(cur, "SELECT 1 FROM app_user WHERE username=%s", name): name = f'{base}{n}'; n += 1
    return name


class CompanyWithOwner(NewCompany):
    owner_username: str
    owner_full_name: str = 'Business Owner'
    owner_password: str
    staff_logins: bool = False            # also create a login per staff role, so every page can be tried


@app.post('/api/start/create')
def start_create(b: CompanyWithOwner, request: Request, response: Response):
    """Start screen, "Create a new company": sets up the company together with a new login for its owner. No sign-in, but it
    needs the setup code. The new owner sees this company only; companies that are already here keep their own owners."""
    _setup_gate(request, only_empty=False); limit('create', client_ip(request), 20, 60)
    u = b.owner_username.strip().lower()
    _check_username(u)
    bad = passwords.problem(b.owner_password, u, b.owner_full_name, b.name)
    if bad: raise Rule(bad)
    if b.staff_logins and u in {x[0] for x in STAFF_LOGINS}: raise Rule(f'"{u}" is one of the sample staff logins. Choose another username.')
    with tx() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(724002)")          # one at a time, so two people can't take the same username
        first = _no_users(cur)
        if one(cur, "SELECT 1 FROM app_user WHERE username=%s", u):
            raise Rule(f'The username "{u}" is already taken. Go back to "Your login" and choose another one. If it is your own login, sign in with it on the start screen instead.')
        uid = one(cur, "INSERT INTO app_user(username,full_name,role,password_hash) VALUES (%s,%s,'admin',%s) RETURNING id",
                  u, b.owner_full_name.strip() or 'Business Owner', hash_password(b.owner_password))['id']
        made = _create_company(cur, b, uid)
        staff = []
        if b.staff_logins:
            for un, fn, role in STAFF_LOGINS:
                un = _free_username(cur, un)          # another company may already have a "books"
                staff.append((un, role, _temp_password(cur, one(cur, "INSERT INTO app_user(username,full_name,role,password_hash,owner_id) VALUES (%s,%s,%s,'',%s) RETURNING id", un, fn, role, uid)['id'])))
        user = one(cur, "SELECT id, username, full_name, role FROM app_user WHERE id=%s", uid)
        system_log(cur, request, u, 'setup' if first else 'new_company', {'company': b.name})
        start_session(cur, request, response, uid, 'admin')
    return {**made, 'user': user, 'staff': _handout(staff)}     # the only time these passwords are shown


@app.get('/api/company/profile')
def get_profile(c: Ctx = Depends(company)):
    with tx() as cur:
        return one(cur, f"SELECT id, code, {', '.join(PROFILE)}, industry, accounting_method, first_period, costing_method FROM company WHERE id=%s", c.cid)


@app.put('/api/company/profile')
def put_profile(b: CompanyProfile, c: Ctx = Depends(company)):
    if c.role != 'admin': raise HTTPException(403, 'Only the owner can change company details.')
    _check_profile(b)
    v = _profile_values(b)
    with tx() as cur:
        if one(cur, "SELECT 1 FROM company WHERE lower(name)=lower(%s) AND id<>%s", v['name'], c.cid): raise Rule('Another company already has that name.')
        cur.execute(f"UPDATE company SET {', '.join(k + '=%s' for k in v)} WHERE id=%s", (*v.values(), c.cid))
        engine.audit(cur, c.cid, c.user['id'], 'company', c.cid, 'profile', {})
    return {'ok': True}


# ---------------- letterhead and print templates ----------------
@app.get('/api/print/setup')
def print_setup(c: Ctx = Depends(company)):
    """Everything needed to print: company details, letterhead and templates. Everyone who can print needs it; it holds no figures."""
    with tx() as cur:
        co = one(cur, "SELECT name, reg_no, tax_no, address1, address2, city, district, postcode, country, phone, email, website, currency_symbol FROM company WHERE id=%s", c.cid)
        lh = one(cur, "SELECT logo, options FROM letterhead WHERE company_id=%s", c.cid)
        ts = all_(cur, "SELECT id, kind, name, is_default, design, updated_at FROM print_template WHERE company_id=%s ORDER BY kind, lower(name)", c.cid)
    return {'company': co, 'letterhead': {**printing.Letterhead().model_dump(), **((lh and lh['options']) or {}), 'logo': lh and lh['logo']},
            'templates': ts, 'can_edit': c.role == 'admin'}


@app.put('/api/print/letterhead')
def save_letterhead(b: printing.Letterhead, c: Ctx = Depends(company)):
    import json
    _owner(c)
    logo = printing.check_logo(b.logo)
    with tx() as cur:
        old = one(cur, "SELECT logo FROM letterhead WHERE company_id=%s", c.cid)
        cur.execute("INSERT INTO letterhead(company_id, logo, options) VALUES (%s,%s,%s) ON CONFLICT (company_id) DO UPDATE SET logo=excluded.logo, options=excluded.options",
                    (c.cid, logo, json.dumps(b.model_dump(exclude={'logo'}))))
        engine.audit(cur, c.cid, c.user['id'], 'letterhead', c.cid, 'update', {'logo_changed': (old and old['logo']) != logo})
    return {'ok': True}


def _template(cur, c, tid):
    t = one(cur, "SELECT * FROM print_template WHERE id=%s AND company_id=%s", tid, c.cid)
    if not t: raise HTTPException(404, 'That template no longer exists.')
    return t


def _save_template(cur, c, b, tid=None):
    import json
    printing.check(b); name = b.name.strip()
    cur.execute("SELECT pg_advisory_xact_lock(724002, %s)", (c.cid,))                # one change at a time, so there is never more than one default
    if one(cur, "SELECT 1 FROM print_template WHERE company_id=%s AND kind=%s AND lower(name)=lower(%s) AND id<>%s", c.cid, b.kind, name, tid or 0):
        raise Rule(f'There is already a template called "{name}" for this. Choose another name.')
    if b.is_default: cur.execute("UPDATE print_template SET is_default=false WHERE company_id=%s AND kind=%s AND id<>%s", (c.cid, b.kind, tid or 0))
    design = json.dumps(b.design.model_dump())
    if tid:
        cur.execute("UPDATE print_template SET name=%s, design=%s, is_default=%s, updated_by=%s, updated_at=now() WHERE id=%s", (name, design, b.is_default, c.user['id'], tid))
    else:
        if one(cur, "SELECT count(*) n FROM print_template WHERE company_id=%s", c.cid)['n'] >= printing.MAX_TEMPLATES: raise Rule('There are too many templates. Delete some you no longer use.')
        tid = one(cur, "INSERT INTO print_template(company_id,kind,name,design,is_default,updated_by) VALUES (%s,%s,%s,%s,%s,%s) RETURNING id", c.cid, b.kind, name, design, b.is_default, c.user['id'])['id']
    return tid


@app.post('/api/print/templates')
def new_template(b: printing.TemplateIn, c: Ctx = Depends(company)):
    _owner(c)
    with tx() as cur:
        tid = _save_template(cur, c, b)
        engine.audit(cur, c.cid, c.user['id'], 'print_template', tid, 'create', {'kind': b.kind, 'name': b.name.strip(), 'default': b.is_default})
    return {'id': tid}


@app.put('/api/print/templates/{tid}')
def put_template(tid: int, b: printing.TemplateIn, c: Ctx = Depends(company)):
    _owner(c)
    with tx() as cur:
        t = _template(cur, c, tid)
        if t['kind'] != b.kind: raise Rule('A template belongs to one report or document. Make a new one instead.')
        _save_template(cur, c, b, tid)
        engine.audit(cur, c.cid, c.user['id'], 'print_template', tid, 'update', {'kind': b.kind, 'name': b.name.strip(), 'default': b.is_default})
    return {'id': tid}


@app.delete('/api/print/templates/{tid}')
def drop_template(tid: int, c: Ctx = Depends(company)):
    _owner(c)
    with tx() as cur:
        t = _template(cur, c, tid)
        cur.execute("DELETE FROM print_template WHERE id=%s", (tid,))
        engine.audit(cur, c.cid, c.user['id'], 'print_template', tid, 'delete', {'kind': t['kind'], 'name': t['name']})
    return {'ok': True}


@app.post('/api/print/default')
def set_default_template(b: printing.DefaultIn, c: Ctx = Depends(company)):
    """Which look a report or document prints with unless someone picks another; none = the built-in Standard."""
    _owner(c)
    if b.kind not in printing.KINDS: raise Rule('There is no such report or document.')
    with tx() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(724002, %s)", (c.cid,))
        if b.id and _template(cur, c, b.id)['kind'] != b.kind: raise Rule('That template belongs to a different report or document.')
        cur.execute("UPDATE print_template SET is_default=false WHERE company_id=%s AND kind=%s AND is_default", (c.cid, b.kind))
        if b.id: cur.execute("UPDATE print_template SET is_default=true WHERE id=%s", (b.id,))
        engine.audit(cur, c.cid, c.user['id'], 'print_template', b.id or 0, 'default', {'kind': b.kind})
    return {'ok': True}


# ---------------- employee logins (owner) ----------------
ROLE_NAMES = {'admin': 'Owner / admin', 'bookkeeper': 'Bookkeeper', 'sales': 'Counter sales', 'store': 'Storekeeper',
              'field_sales': 'Field salesperson', 'cashier': 'Cashier (POS)'}


ONE_OWNER = 'Each company has one owner. Choose another role for this login.'


def _owner(c: Ctx):
    if c.role != 'admin': raise HTTPException(403, 'Only the owner can do this.')


def _check_username(username):
    if not re.fullmatch(r'[a-z0-9._-]{3,30}', username): raise Rule('Username: 3 to 30 letters, digits, dots, dashes or underscores, no spaces.')


def _temp_password(cur, uid):
    """A random password for someone else's login, shown once to the owner. It works for 24 hours and only to choose a new
    one, so the owner never knows the password a person really uses."""
    pw = new_password()
    cur.execute("UPDATE app_user SET password_hash=%s, must_change=true, password_expires=now() + make_interval(hours => %s) WHERE id=%s",
                (hash_password(pw), passwords.TEMP_HOURS, uid))
    return pw


class NewUser(BaseModel):
    username: str
    full_name: str
    role: str


class EditUser(BaseModel):
    full_name: str
    role: str
    active: bool = True
    reset_password: bool = False         # give them a new temporary password


def _made_records(cur, uids):
    """Which of these logins some record names: documents, orders, till shifts, the audit trail and so on. Read from the database's own
    links, so a table added later counts too. Changes to their own login (password, two-step sign-in) are not records."""
    import backup
    links = [(t, col) for t, col, up in backup._foreign_keys(cur) if up == 'app_user' and t not in ('audit_log', 'user_session', 'known_device')]
    q = ["SELECT user_id uid FROM audit_log WHERE user_id = ANY(%s) AND NOT (entity='user' AND entity_id IS NOT DISTINCT FROM user_id)"]
    q += [f'SELECT "{col}" FROM "{t}" WHERE "{col}" = ANY(%s)' for t, col in links]
    return {r['uid'] for r in all_(cur, ' UNION '.join(q), *[uids] * len(q))}


@app.get('/api/users')
def list_users(c: Ctx = Depends(ctx)):
    _owner(c)
    with tx() as cur:
        rows = all_(cur, "SELECT id, username, full_name, role, active, mfa_on, mfa_waived FROM app_user WHERE id=%s OR owner_id=%s ORDER BY active DESC, role, username", c.boss, c.boss)
        used = _made_records(cur, [r['id'] for r in rows])
    for r in rows: r['can_delete'] = r['id'] != c.boss and r['id'] not in used
    return {'users': rows, 'roles': ROLE_NAMES, 'portals': {r: [p for p, roles in PORTALS.items() if r in roles] for r in ROLE_NAMES}}


@app.post('/api/users')
def add_user(b: NewUser, c: Ctx = Depends(ctx)):
    _owner(c)
    u = b.username.strip().lower()
    _check_username(u)
    if b.role not in ROLE_NAMES: raise Rule('Choose a role.')
    if not b.full_name.strip(): raise Rule("Enter the person's name.")
    if b.role == 'admin': raise Rule(ONE_OWNER)
    with tx() as cur:
        if one(cur, "SELECT 1 FROM app_user WHERE username=%s", u): raise Rule(f'The username "{u}" is already taken.')
        uid = one(cur, "INSERT INTO app_user(username,full_name,role,password_hash,owner_id) VALUES (%s,%s,%s,'',%s) RETURNING id", u, b.full_name.strip(), b.role, c.boss)['id']
        pw = _temp_password(cur, uid)
        engine.audit(cur, c.cid, c.user['id'], 'user', uid, 'create', {'username': u, 'role': b.role})
    return {'id': uid, 'login': _handout([(u, b.role, pw)])[0]}      # the only time this password is shown


@app.put('/api/users/{uid}')
def edit_user(uid: int, b: EditUser, c: Ctx = Depends(ctx)):
    _owner(c)
    if b.role not in ROLE_NAMES: raise Rule('Choose a role.')
    if not b.full_name.strip(): raise Rule("Enter the person's name.")
    with tx() as cur:
        u = one(cur, "SELECT * FROM app_user WHERE id=%s AND (id=%s OR owner_id=%s) FOR UPDATE", uid, c.boss, c.boss)
        if not u: raise HTTPException(404)
        if uid == c.user['id']:
            if b.reset_password: raise Rule('Change your own password from the menu under your name (it asks for the current one).')
            if b.role != 'admin' or not b.active: raise Rule("You can't remove your own owner access or switch off your own login.")
        elif b.role == 'admin': raise Rule(ONE_OWNER)
        cur.execute("UPDATE app_user SET full_name=%s, mfa_waived=mfa_waived AND role=%s, role=%s, active=%s WHERE id=%s", (b.full_name.strip(), b.role, b.role, b.active, uid))
        if b.reset_password or b.role != u['role'] or not b.active:      # new password, new role or switched off: their open sessions end
            end_sessions(cur, uid)
        pw = _temp_password(cur, uid) if b.reset_password else None
        engine.audit(cur, c.cid, c.user['id'], 'user', uid, 'edit', {'username': u['username'], 'role': b.role, 'role_was': u['role'], 'active': b.active, 'active_was': u['active'], 'password_reset': b.reset_password})
    return {'ok': True, 'login': _handout([(u['username'], b.role, pw)])[0] if pw else None}


@app.delete('/api/users/{uid}')
def delete_user(uid: int, c: Ctx = Depends(ctx)):
    """For a login made by mistake. Once someone has made a record, the login stays (switched off), so the history keeps their name."""
    _owner(c)
    if uid == c.user['id']: raise Rule("You can't delete your own login. Settings → Backup & reset removes it with everything you own.")
    kept = "This person has already made records here, so their login can't be deleted. Switch it off instead: they can't sign in, and your history keeps their name."
    try:
        with tx() as cur:
            u = one(cur, "SELECT id, username, full_name, role FROM app_user WHERE id=%s AND owner_id=%s FOR UPDATE", uid, c.boss)
            if not u: raise HTTPException(404)
            if _made_records(cur, [uid]): raise Rule(kept)
            # what they did to their own login moves into the entry about the deletion, so the audit trail loses nothing
            own = all_(cur, "DELETE FROM audit_log WHERE user_id=%s RETURNING at, action", uid)
            cur.execute("DELETE FROM app_user WHERE id=%s", (uid,))      # also ends their sessions
            engine.audit(cur, c.cid, c.user['id'], 'user', uid, 'delete', {'username': u['username'], 'full_name': u['full_name'], 'role': u['role'], 'own_changes': sorted(own, key=lambda x: x['at'])})
    except psycopg.IntegrityError:           # they made one at this very moment: the database keeps the login
        raise Rule(kept)
    return {'ok': True}


@app.post('/api/users/{uid}/mfa-reset')
def reset_user_mfa(uid: int, c: Ctx = Depends(ctx)):
    """Someone lost their phone and recovery codes: the owner turns their two-step sign-in off and signs them out everywhere."""
    _owner(c); _confirmed(c)
    if uid == c.user['id']: raise Rule('Use a recovery code for your own login, or run set_password.py --reset-mfa on the office PC.')
    with tx() as cur:
        if not one(cur, "SELECT 1 FROM app_user WHERE id=%s AND owner_id=%s", uid, c.boss): raise HTTPException(404)
        cur.execute(MFA_OFF + " WHERE id=%s", (uid,))
        end_sessions(cur, uid)
        engine.audit(cur, c.cid, c.user['id'], 'user', uid, 'mfa_reset', {})
    return {'ok': True}


class MyPassword(BaseModel):
    current: str
    new: str


@app.put('/api/me/password')
def change_my_password(b: MyPassword, request: Request, response: Response, c: Ctx = Depends(signed_in)):
    with tx() as cur:
        bad = _password_problem(cur, b.new, c.user['username'], c.user['full_name'], c.boss)
    if bad: raise Rule(bad)
    if b.new == b.current: raise Rule('Choose a password different from the current one.')
    _verify_me(c, request, b.current, ask_code=False)
    with tx() as cur:
        cur.execute("UPDATE app_user SET password_hash=%s, must_change=false, password_expires=NULL WHERE id=%s", (hash_password(b.new), c.user['id']))
        engine.audit(cur, None, c.user['id'], 'user', c.user['id'], 'password_change', {})
        end_sessions(cur, c.user['id'])
        start_session(cur, request, response, c.user['id'])     # this browser carries on; every other session of this login has ended
    return {'ok': True}


# ---------------- backup, restore, reset (owner) ----------------
@app.get('/api/admin/backup')
def download_backup(request: Request, c: Ctx = Depends(ctx)):
    import backup, json
    _owner(c); _confirmed(c); limit('backup', c.user['id'], 10, 60)
    with tx() as cur:
        data = backup.dump(cur, c.boss)              # this owner's companies and logins, nobody else's
        engine.audit(cur, c.cid, c.user['id'], 'system', 0, 'backup', data['summary'])
        system_log(cur, request, c.user['username'], 'backup', data['summary'])
    name = f"msb-ledger-backup-{datetime.datetime.now().strftime('%Y-%m-%d-%H%M')}.json"
    return Response(json.dumps(data, separators=(',', ':')), media_type='application/json',
                    headers={'Content-Disposition': f'attachment; filename="{name}"', 'Cache-Control': 'no-store'})


@app.post('/api/admin/restore')
async def restore_backup(request: Request, response: Response, c: Ctx = Depends(ctx)):
    import backup
    _owner(c); _confirmed(c); limit('restore', c.user['id'], 10, 60)
    data = await _upload(request)
    try:
        with tx() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(724003)")
            counts, renamed = backup.load_for(cur, data, c.boss); _drop_foreign_mfa(cur)
            system_log(cur, request, c.user['username'], 'restore', {'backup_of': data.get('created_at'), 'summary': data.get('summary')})
    except ValueError as e:
        raise Rule(str(e))
    except psycopg.IntegrityError:
        raise Rule('This backup is damaged or was changed: its records contradict each other. Nothing was changed.')
    clear_cookie(request, response)          # restoring ends every session of this owner and their staff, this one too
    return {'ok': True, 'restored': counts, 'renamed': renamed, 'summary': data.get('summary'), 'created_at': data.get('created_at')}


def _first_run_load(request, data, new_logins=None):
    """Start screen on an empty system: load a backup (or the bundled sample) without signing in. Refused once any login exists."""
    import backup
    try:
        with tx() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(724002)")
            if not _no_users(cur): raise HTTPException(409, 'This system is already set up. Sign in instead.')
            counts = backup.load(cur, data); _drop_foreign_mfa(cur)
            system_log(cur, request, None, 'load_backup' if new_logins is None else 'load_sample', {'backup_of': data.get('created_at'), 'summary': data.get('summary')})
            if new_logins is not None:         # the sample company: every login gets a new temporary password
                new_logins += [(u['username'], u['role'], _temp_password(cur, u['id'])) for u in all_(cur, "SELECT id, username, role FROM app_user ORDER BY id")]
    except ValueError as e:
        raise Rule(str(e))
    except psycopg.IntegrityError:
        raise Rule('This backup is damaged or was changed: its records contradict each other. Nothing was changed.')
    return {'ok': True, 'restored': counts, 'summary': data.get('summary')}


@app.post('/api/setup/restore')
async def first_run_restore(request: Request):
    """Start screen: "Open an existing company" from a backup file."""
    _setup_gate(request)                 # before reading the upload
    return _first_run_load(request, await _upload(request))


@app.post('/api/setup/sample')
def first_run_sample(request: Request):
    """Start screen: "Explore a sample company": two made-up companies with three months of activity.
    Every login gets a new random password, returned here once."""
    import gzip, json
    _setup_gate(request)
    with gzip.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'sample', 'sample_company.json.gz')) as fh:
        data = json.load(fh)
    made = []
    for u in data['tables']['app_user']: u['password_hash'] = ''
    done = _first_run_load(request, data, made)
    return {**done, 'logins': _handout(made)}


class DeleteCompanyIn(BaseModel):
    confirm_name: str


@app.post('/api/company/delete')
def delete_company(b: DeleteCompanyIn, c: Ctx = Depends(company)):
    """Owner only: delete the open company and all its data. Other companies and the logins stay."""
    import backup
    _owner(c); _confirmed(c)
    with tx() as cur:
        co = one(cur, "SELECT id, name FROM company WHERE id=%s", c.cid)
        if b.confirm_name.strip().lower() != co['name'].strip().lower():
            raise Rule(f'Type the company name exactly ({co["name"]}) to confirm.')
        cur.execute("SELECT pg_advisory_xact_lock(724003)")
        counts = backup.delete_company(cur, c.cid)
        engine.audit(cur, None, c.user['id'], 'company', c.cid, 'delete', {'name': co['name'], 'documents': counts.get('document', 0)})
    return {'ok': True, 'deleted': co['name'], 'documents': counts.get('document', 0)}


# ---------------- audit pack (owner edits; owner and bookkeeper can view and download) ----------------
class NewPack(BaseModel):
    title: Optional[str] = None
    date_from: datetime.date
    date_to: datetime.date
    compare: bool = True


class PackEdit(BaseModel):
    title: str
    prepared_by: Optional[str] = None
    approved_by: Optional[str] = None
    cover_note: Optional[str] = None
    edits: dict = {}


def _pack_view(c: Ctx):
    if c.role not in ('admin', 'bookkeeper'): raise HTTPException(403, 'Only the owner and the bookkeeper can open audit packs.')


def _pack(cur, c, pid):
    p = one(cur, "SELECT * FROM audit_pack WHERE id=%s AND company_id=%s", pid, c.cid)
    if not p: raise HTTPException(404, 'Audit pack not found.')
    return p


def _pack_company(cur, p):
    """Name, address and logo for a pack: as they were when it was finalised, or as they are now for a draft."""
    if p['company_info']: return p['company_info']
    co = one(cur, "SELECT name, code, reg_no, address1, address2, city, country, currency_symbol FROM company WHERE id=%s", p['company_id'])
    r = one(cur, "SELECT logo FROM letterhead WHERE company_id=%s", p['company_id']) if p['status'] == 'draft' else None     # packs from before logos stay without one
    return {**co, 'logo': r and r['logo']}


def _pack_reports(cur, p):
    import auditpack
    return p['snapshot'] if p['status'] == 'final' and p['snapshot'] else auditpack.to_json(auditpack.build(cur, p))


@app.get('/api/audit-packs')
def list_packs(c: Ctx = Depends(company)):
    _pack_view(c)
    with tx() as cur:
        return all_(cur, """SELECT p.id, p.title, p.date_from, p.date_to, p.status, p.updated_at, p.finalized_at, u.full_name finalized_by_name
                            FROM audit_pack p LEFT JOIN app_user u ON u.id=p.finalized_by WHERE p.company_id=%s ORDER BY p.id DESC""", c.cid)


@app.post('/api/audit-packs')
def new_pack(b: NewPack, c: Ctx = Depends(company)):
    _owner(c)
    if b.date_to < b.date_from: raise Rule('The period ends before it starts.')
    if (b.date_to - b.date_from).days > 800: raise Rule('Choose a period of at most two years.')
    with tx() as cur:
        name = one(cur, "SELECT name FROM company WHERE id=%s", c.cid)['name']
        title = (b.title or '').strip() or f"{name}: audit pack {b.date_from:%d %b %Y} to {b.date_to:%d %b %Y}"
        pid = one(cur, """INSERT INTO audit_pack(company_id,title,date_from,date_to,compare,prepared_by,created_by)
                          VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id""", c.cid, title, b.date_from, b.date_to, b.compare, c.user['full_name'], c.user['id'])['id']
        engine.audit(cur, c.cid, c.user['id'], 'audit_pack', pid, 'create', {'from': b.date_from, 'to': b.date_to})
    return {'id': pid}


@app.get('/api/audit-packs/{pid}')
def get_pack(pid: int, c: Ctx = Depends(company)):
    _pack_view(c); limit('report', c.user['id'], 120, 1)
    with tx() as cur:
        p = _pack(cur, c, pid)
        reps = _pack_reports(cur, p)
        co = {k: v for k, v in _pack_company(cur, p).items() if k != 'logo'}
        fin = one(cur, "SELECT full_name FROM app_user WHERE id=%s", p['finalized_by']) if p['finalized_by'] else None
    meta = {k: p[k] for k in ('id', 'title', 'date_from', 'date_to', 'compare', 'prepared_by', 'approved_by', 'cover_note', 'edits', 'status', 'updated_at', 'finalized_at')}
    return {**meta, 'finalized_by': fin and fin['full_name'], 'company': co, 'reports': reps, 'can_edit': c.role == 'admin' and p['status'] == 'draft'}


@app.put('/api/audit-packs/{pid}')
def save_pack(pid: int, b: PackEdit, c: Ctx = Depends(company)):
    """Owner only: wording, notes, sign-off names and figure edits. A figure edit needs a reason and keeps the ledger figure."""
    import auditpack, json
    _owner(c)
    if not b.title.strip(): raise Rule('Give the pack a title.')
    e = b.edits or {}
    clean = {'titles': {k: str(v)[:200] for k, v in (e.get('titles') or {}).items() if k in auditpack.TITLE and str(v).strip()},
             'notes': {k: str(v)[:4000] for k, v in (e.get('notes') or {}).items() if k in auditpack.TITLE and str(v).strip()},
             'labels': {k: str(v)[:300] for k, v in (e.get('labels') or {}).items() if str(v).strip()},
             'hidden': sorted({str(k) for k in (e.get('hidden') or [])}), 'values': {}}
    with tx() as cur:
        p = _pack(cur, c, pid)
        if p['status'] != 'draft': raise Rule('This pack is final and can no longer be changed. Make a copy to work on a new version.')
        old_vals = (p['edits'] or {}).get('values', {})
        for k, v in (e.get('values') or {}).items():
            parts = k.split('|')
            if len(parts) != 3 or parts[0] not in auditpack.EDITABLE: raise Rule('Only figures on the statements can be changed; the ledger listings are evidence.')
            try: val = Decimal(str(v.get('value')).replace(',', ''))
            except Exception: raise Rule(f'"{v.get("value")}" is not a number.')
            if not val.is_finite(): raise Rule(f'"{v.get("value")}" is not a number.')
            if abs(val) >= Decimal('1e12'): raise Rule('That figure is far too large.')
            reason = (v.get('reason') or '').strip()
            if len(reason) < 3: raise Rule('Give a reason for every changed figure (it is printed in the schedule of edits).')
            prev = old_vals.get(k)
            same = prev and str(prev.get('value')) == str(val) and prev.get('reason') == reason
            clean['values'][k] = prev if same else {'value': str(val), 'reason': reason[:500], 'by': c.user['full_name'],
                                                     'at': datetime.datetime.now().strftime('%d %b %Y %H:%M')}
        # hiding is only for lines that are all zero (a hidden non-zero line would make the totals look wrong)
        test = {**p, 'edits': {**clean, 'hidden': []}}
        zero_lines = set()
        for rep in auditpack.build(cur, test):
            money = [col['key'] for col in rep['columns'] if col['kind'] in ('money', 'qty')]
            for r in rep['rows']:
                if r['kind'] == 'line' and all(not (r['cells'].get(m) not in (None, '') and Decimal(str(r['cells'][m])) != 0) for m in money):
                    zero_lines.add(f'{rep["key"]}|{r["key"]}')
        bad = [h for h in clean['hidden'] if h not in zero_lines]
        if bad: raise Rule('Only lines with no amounts can be hidden; change the figure instead (it will be listed in the schedule of edits).')
        changed = [k for k in clean['values'] if old_vals.get(k) != clean['values'][k]] + [k for k in old_vals if k not in clean['values']]
        cur.execute("""UPDATE audit_pack SET title=%s, prepared_by=%s, approved_by=%s, cover_note=%s, edits=%s, updated_at=now() WHERE id=%s""",
                    (b.title.strip()[:200], (b.prepared_by or '').strip() or None, (b.approved_by or '').strip() or None, (b.cover_note or '').strip() or None,
                     json.dumps(clean), pid))
        engine.audit(cur, c.cid, c.user['id'], 'audit_pack', pid, 'edit', {
            'figures_changed': [{'cell': k, 'from_ledger_to': (clean['values'].get(k) or {}).get('value', 'restored'), 'reason': (clean['values'].get(k) or {}).get('reason')} for k in changed]})
    return {'ok': True}


class Finalize(BaseModel):
    lock_period: bool = False


@app.post('/api/audit-packs/{pid}/finalize')
def finalize_pack(pid: int, b: Finalize, c: Ctx = Depends(company)):
    """Owner only: freeze the pack exactly as it is now (it downloads the same forever); optionally lock the period too."""
    import auditpack, json
    _owner(c)
    with tx() as cur:
        p = _pack(cur, c, pid)
        if p['status'] != 'draft': raise Rule('This pack is already final.')
        snap = auditpack.to_json(auditpack.build(cur, p))
        cur.execute("UPDATE audit_pack SET status='final', snapshot=%s, company_info=%s, finalized_by=%s, finalized_at=now(), updated_at=now() WHERE id=%s",
                    (json.dumps(snap), json.dumps(_pack_company(cur, p)), c.user['id'], pid))
        if b.lock_period:
            cur.execute("UPDATE company SET locked_until=greatest(coalesce(locked_until, %s), %s) WHERE id=%s", (p['date_to'], p['date_to'], c.cid))
        engine.audit(cur, c.cid, c.user['id'], 'audit_pack', pid, 'finalize', {'lock_period': b.lock_period})
    return {'ok': True}


@app.post('/api/audit-packs/{pid}/copy')
def copy_pack(pid: int, c: Ctx = Depends(company)):
    """Owner only: a new draft with the same period and edits (a final pack itself never changes)."""
    import json
    _owner(c)
    with tx() as cur:
        p = _pack(cur, c, pid)
        nid = one(cur, """INSERT INTO audit_pack(company_id,title,date_from,date_to,compare,prepared_by,approved_by,cover_note,edits,created_by)
                          VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id""", c.cid, p['title'] + ' (revised)', p['date_from'], p['date_to'], p['compare'],
                  p['prepared_by'], p['approved_by'], p['cover_note'], json.dumps(p['edits'] or {}), c.user['id'])['id']
        engine.audit(cur, c.cid, c.user['id'], 'audit_pack', nid, 'copy', {'from_pack': pid})
    return {'id': nid}


@app.delete('/api/audit-packs/{pid}')
def delete_pack(pid: int, c: Ctx = Depends(company)):
    _owner(c)
    with tx() as cur:
        p = _pack(cur, c, pid)
        if p['status'] != 'draft': raise Rule('A final pack is kept as a record and cannot be deleted.')
        cur.execute("DELETE FROM audit_pack WHERE id=%s", (pid,))
        engine.audit(cur, c.cid, c.user['id'], 'audit_pack', pid, 'delete', {'title': p['title']})
    return {'ok': True}


@app.get('/api/audit-packs/{pid}/file/{kind}')
def pack_file(pid: int, kind: str, c: Ctx = Depends(company)):
    import packfiles
    _pack_view(c)
    if kind not in ('pdf', 'xlsx'): raise HTTPException(404)
    limit('file', c.user['id'], 20, 10)
    with tx() as cur:
        p = _pack(cur, c, pid)
        reps = _pack_reports(cur, p)
        co = _pack_company(cur, p)
        fin = one(cur, "SELECT full_name FROM app_user WHERE id=%s", p['finalized_by']) if p['finalized_by'] else None
        engine.audit(cur, c.cid, c.user['id'], 'audit_pack', pid, f'download_{kind}', {})
    meta = {**p, 'finalized_by_name': fin and fin['full_name']}
    data = packfiles.pdf(meta, co, reps) if kind == 'pdf' else packfiles.xlsx(meta, co, reps)
    safe = re.sub(r'[^A-Za-z0-9 ._-]', '', p['title'])[:80].strip() or 'audit-pack'
    media = 'application/pdf' if kind == 'pdf' else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
    return Response(data, media_type=media, headers={'Content-Disposition': f'attachment; filename="{safe}.{kind}"', 'Cache-Control': 'no-store'})


# ---------------- beginning balances (like Peachtree's "Chart of Accounts Beginning Balances") ----------------
BB_REF, BB_STOCK_REF = 'BEGINNING-BAL', 'BEGINNING-STOCK'
DEBIT_TYPES = ('asset', 'cogs', 'expense')          # natural debit balances; the rest are natural credits
DERIVED = ('CUSTOMER', 'SUPPLIER', 'AR_CONTROL', 'AP_CONTROL', 'STOCK', 'OB_SUSPENSE')


def _bb_state(cur, cid):
    """Opening amounts as they stand: every posted opening-balance document (imported ones included), per account and per item."""
    ob = "SELECT id FROM document WHERE company_id=%s AND doc_type='OB' AND status='posted'"
    per_acc = {r['account_id']: D(r['n']) for r in all_(cur, f"SELECT account_id, sum(debit-credit) n FROM gl_entry WHERE document_id IN ({ob}) GROUP BY 1", cid)}
    mine = one(cur, "SELECT id, doc_date FROM document WHERE company_id=%s AND doc_type='OB' AND status='posted' AND reference=%s", cid, BB_REF)
    mine_acc = {r['account_id']: D(r['n']) for r in all_(cur, "SELECT account_id, sum(debit-credit) n FROM gl_entry WHERE document_id=%s GROUP BY 1", mine['id'])} if mine else {}
    stock_doc = one(cur, "SELECT id, doc_date FROM document WHERE company_id=%s AND doc_type='OB' AND status='posted' AND reference=%s", cid, BB_STOCK_REF)
    other_moves = one(cur, f"""SELECT count(*) n FROM stock_move WHERE company_id=%s AND document_id NOT IN
                              (SELECT id FROM document WHERE company_id=%s AND doc_type='OB' AND status='posted' AND reference=%s)""", cid, cid, BB_STOCK_REF)['n']
    stock = {r['item_id']: r for r in all_(cur, f"SELECT item_id, sum(qty) qty, sum(value) value FROM stock_move WHERE document_id IN ({ob}) GROUP BY 1", cid)}
    return per_acc, mine, mine_acc, stock_doc, stock, other_moves == 0


@app.get('/api/opening-balances')
def get_opening_balances(c: Ctx = Depends(company)):
    c.need('accounting')
    with tx() as cur:
        per_acc, mine, _, stock_doc, stock, stock_editable = _bb_state(cur, c.cid)
        co = one(cur, "SELECT first_period, fiscal_year_start, locked_until, currency_symbol FROM company WHERE id=%s", c.cid)
        default = (co['first_period'] - datetime.timedelta(days=1)) if co['first_period'] else datetime.date.today().replace(month=1, day=1) - datetime.timedelta(days=1)
        nat = lambda a, n: n if a['type'] in DEBIT_TYPES else -n
        accounts = [{'id': a['id'], 'code': a['code'], 'name': a['name'], 'type': a['type'], 'special': a['special'], 'amount': r2(nat(a, per_acc.get(a['id'], D(0))))}
                    for a in all_(cur, "SELECT id, code, name, type, special FROM account WHERE company_id=%s AND active AND coalesce(special,'') <> ALL(%s) ORDER BY code", c.cid, list(DERIVED))]
        parties = lambda table, sign: [{'id': p['id'], 'code': p['code'], 'name': p['name'], 'amount': r2(sign * per_acc.get(p['account_id'], D(0)))}
                                       for p in all_(cur, f"SELECT id, code, name, account_id FROM {table} WHERE company_id=%s AND active ORDER BY code", c.cid)]
        items = [{'id': i['id'], 'code': i['code'], 'description': i['description'], 'unit': i['base_uom'],
                  'qty': D(stock[i['id']]['qty']) if i['id'] in stock else D(0),
                  'unit_cost': (D(stock[i['id']]['value']) / D(stock[i['id']]['qty'])).quantize(Decimal('0.000001')) if i['id'] in stock and D(stock[i['id']]['qty']) else D(0),
                  'value': r2(D(stock[i['id']]['value'])) if i['id'] in stock else D(0)}
                 for i in all_(cur, "SELECT id, code, description, base_uom FROM item WHERE company_id=%s AND active AND stock_control ORDER BY code", c.cid)]
        suspense = r2(-sum((v for k, v in per_acc.items() if one(cur, "SELECT special FROM account WHERE id=%s", k)['special'] == 'OB_SUSPENSE'), D(0)))
        first_ob = one(cur, "SELECT min(doc_date) d FROM document WHERE company_id=%s AND doc_type='OB' AND status='posted'", c.cid)['d']
        customers, suppliers = parties('customer', 1), parties('supplier', -1)
    return {'as_at': (mine or stock_doc or {}).get('doc_date') or first_ob or default, 'posted': bool(mine or stock_doc or first_ob), 'locked_until': co['locked_until'],
            'accounts': accounts, 'customers': customers, 'suppliers': suppliers, 'items': items,
            'stock_editable': stock_editable, 'suspense': suspense}


class OBLine(BaseModel):
    id: int
    amount: float = 0


class OBItem(BaseModel):
    id: int
    qty: float = 0
    unit_cost: float = 0


class OBIn(BaseModel):
    as_at: datetime.date
    accounts: list[OBLine] = []
    customers: list[OBLine] = []
    suppliers: list[OBLine] = []
    items: Optional[list[OBItem]] = None      # None = leave opening stock as it is


@app.put('/api/opening-balances')
def save_opening_balances(b: OBIn, c: Ctx = Depends(company)):
    """Save the opening amounts as one 'Beginning balances' document (re-posted on every save). Imported opening balances
    stay; this records the difference needed to reach the amounts entered. Any imbalance goes to Opening Balance Suspense."""
    c.need('accounting')
    if b.as_at > datetime.date.today(): raise Rule('The beginning balances date can\'t be in the future.')
    big = Decimal('1e12')
    with tx() as cur:
        per_acc, mine, mine_acc, stock_doc, stock, stock_editable = _bb_state(cur, c.cid)
        legacy = {k: v - mine_acc.get(k, D(0)) for k, v in per_acc.items()}
        lines = []                                                     # (account_id, signed debit amount)
        def want(aid, natural_debit_amount, label):
            if abs(natural_debit_amount) >= big: raise Rule(f'{label}: that amount is far too large.')
            delta = r2(natural_debit_amount - legacy.get(aid, D(0)))
            if delta: lines.append((aid, delta, label))
        for l in b.accounts:
            a = one(cur, "SELECT id, code, name, type, special, active FROM account WHERE id=%s AND company_id=%s", l.id, c.cid)
            if not a: raise Rule('That account belongs to another company.')
            if a['special'] in DERIVED: raise Rule(f'{a["code"]} {a["name"]} is worked out from customers, suppliers or stock; enter those instead.')
            n = r2(D(str(l.amount)))
            want(a['id'], n if a['type'] in DEBIT_TYPES else -n, f'{a["code"]} {a["name"]}')
        for table, rows, sign in (('customer', b.customers, 1), ('supplier', b.suppliers, -1)):
            for l in rows:
                p = one(cur, f"SELECT account_id, code, name FROM {table} WHERE id=%s AND company_id=%s", l.id, c.cid)
                if not p: raise Rule(f'That {table} belongs to another company.')
                want(p['account_id'], sign * r2(D(str(l.amount))), f'{p["code"]} {p["name"]}')
        # accounts left out of this save keep what this document gave them before? No: what is entered is the full picture.
        sent = {l.id for l in b.accounts} | {one(cur, "SELECT account_id FROM customer WHERE id=%s", l.id)['account_id'] for l in b.customers} \
               | {one(cur, "SELECT account_id FROM supplier WHERE id=%s", l.id)['account_id'] for l in b.suppliers}
        for aid, n in mine_acc.items():                                 # accounts this document set before but not sent now: keep them
            sp = one(cur, "SELECT special FROM account WHERE id=%s", aid)['special']
            if aid not in sent and sp not in ('OB_SUSPENSE', 'STOCK') and n:
                lines.append((aid, r2(n), 'Opening balance'))
        if mine: engine.cancel(cur, mine['id'], c.user['id'], allow_locked=True)
        doc = None
        if lines:
            doc = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,description,reference,created_by)
                              VALUES (%s,'OB',%s,%s,'Beginning balances',%s,%s) RETURNING id, doc_no""",
                      c.cid, engine.next_no(cur, c.cid, 'OB'), b.as_at, BB_REF, c.user['id'])
            for i, (aid, n, label) in enumerate(lines, 1):
                cur.execute("INSERT INTO document_line(document_id,seq,account_id,debit,credit,description) VALUES (%s,%s,%s,%s,%s,%s)",
                            (doc['id'], i, aid, n if n > 0 else 0, -n if n < 0 else 0, label))
            engine.post(cur, doc['id'], c.user['id'], allow_locked=True)
        # opening stock: only until trading starts (afterwards changing it would break the average costs: use stock adjustments)
        stock_no = None
        if b.items is not None:
            cur_stock = {i: (D(r['qty']), r2(D(r['value']))) for i, r in stock.items()}
            new_stock = {l.id: (D(str(l.qty)), r2(D(str(l.qty)) * D(str(l.unit_cost)))) for l in b.items if l.qty or l.unit_cost}
            changed = any(cur_stock.get(k, (D(0), D(0))) != v for k, v in new_stock.items() if v[0]) or any(k not in new_stock and v[0] for k, v in cur_stock.items())
            if changed:
                if not stock_editable: raise Rule('Opening stock can no longer change: items have been bought, sold, moved or adjusted since. Use a stock adjustment instead.')
                for l in b.items:
                    if l.qty < 0 or l.unit_cost < 0: raise Rule('Opening quantities and costs can\'t be negative.')
                    if l.qty and not one(cur, "SELECT 1 FROM item WHERE id=%s AND company_id=%s", l.id, c.cid): raise Rule('That item belongs to another company.')
                if stock_doc: engine.cancel(cur, stock_doc['id'], c.user['id'], allow_locked=True)
                keep = [l for l in b.items if l.qty > 0]
                if keep:
                    sd = one(cur, """INSERT INTO document(company_id,doc_type,doc_no,doc_date,description,reference,created_by)
                                     VALUES (%s,'OB',%s,%s,'Beginning balances: stock',%s,%s) RETURNING id, doc_no""",
                             c.cid, engine.next_no(cur, c.cid, 'OB'), b.as_at, BB_STOCK_REF, c.user['id'])
                    for i, l in enumerate(keep, 1):
                        cur.execute("""INSERT INTO document_line(document_id,seq,item_id,qty,uom_rate,unit_cost,description)
                                       VALUES (%s,%s,%s,%s,1,%s,'Opening stock')""", (sd['id'], i, l.id, l.qty, l.unit_cost))
                    engine.post(cur, sd['id'], c.user['id'], allow_locked=True)
                    stock_no = sd['doc_no']
        elif stock_doc and b.as_at != stock_doc['doc_date'] and stock_editable:
            cur.execute("UPDATE document SET doc_date=%s WHERE id=%s", (b.as_at, stock_doc['id']))
            cur.execute("UPDATE gl_entry SET entry_date=%s WHERE document_id=%s", (b.as_at, stock_doc['id']))
            cur.execute("UPDATE stock_move SET move_date=%s WHERE document_id=%s", (b.as_at, stock_doc['id']))
        engine.audit(cur, c.cid, c.user['id'], 'opening_balances', 0, 'save', {'as_at': b.as_at, 'document': doc and doc['doc_no'], 'stock_document': stock_no})
    return {'ok': True, 'document': doc and doc['doc_no'], 'stock_document': stock_no}


class ResetIn(BaseModel):
    confirm: str


@app.post('/api/admin/reset')
def reset_system(b: ResetIn, request: Request, response: Response, c: Ctx = Depends(ctx)):
    """Deletes everything this owner has: their companies, documents and logins. Other owners' companies stay. When nobody else
    is left, the next visit starts from the beginning."""
    import backup
    _owner(c); _confirmed(c)
    if b.confirm.strip() != 'RESET': raise Rule('Type RESET in capitals to confirm.')
    with tx() as cur:
        cur.execute("SELECT pg_advisory_xact_lock(724003)")
        had = {'companies': [x['name'] for x in all_(cur, "SELECT name FROM company WHERE owner_id=%s ORDER BY id", c.boss)],
               'documents': one(cur, "SELECT count(*) n FROM document d JOIN company co ON co.id=d.company_id WHERE co.owner_id=%s", c.boss)['n']}
        backup.delete_owner(cur, c.boss)     # sessions included: nobody stays signed in
        system_log(cur, request, c.user['username'], 'reset', had)
    clear_cookie(request, response)
    return {'ok': True}


class Clear(BaseModel):
    entry_ids: list[int]
    cleared_on: Optional[datetime.date]


@app.post('/api/bank/clear')
def bank_clear(b: Clear, c: Ctx = Depends(company)):
    c.need('accounting')
    with tx() as cur:
        cur.execute("UPDATE gl_entry SET cleared_on=%s WHERE id = ANY(%s) AND company_id=%s", (b.cleared_on, b.entry_ids, c.cid))
        engine.audit(cur, c.cid, c.user['id'], 'bank', None, 'clear' if b.cleared_on else 'unclear', {'entries': b.entry_ids, 'cleared_on': b.cleared_on})
    return {'ok': True}


def _own_code(cur, c: Ctx, code):
    if not one(cur, "SELECT 1 FROM company WHERE code=%s AND owner_id=%s", code.upper(), c.boss): raise HTTPException(404, 'You have no company with that code.')


@app.post('/api/admin/copy/{src}/{dst}')
def copy_company(src: str, dst: str, c: Ctx = Depends(ctx)):
    """Owner only: copy items (with stock), customers and suppliers from one group company into the other."""
    if c.role != 'admin': raise HTTPException(403, 'Only the owner can copy between companies.')
    limit('import', c.user['id'], 20, 60)
    import copy_company as cc
    with tx() as cur:
        _own_code(cur, c, src); _own_code(cur, c, dst)
        return {k: str(v) for k, v in cc.copy_into(cur, src.upper(), dst.upper(), c.user['id']).items()}


@app.post('/api/admin/reimport/{code}')
def reimport(code: str, c: Ctx = Depends(ctx)):
    if c.role != 'admin': raise HTTPException(403, 'Only the owner can re-import.')
    limit('import', c.user['id'], 20, 60)
    with tx() as cur:
        _own_code(cur, c, code)
        log = importer.run(cur, code.upper())
        engine.audit(cur, None, c.user['id'], 'company', None, 'reimport', {'company': code, **{k: str(v) for k, v in log.items()}})
        return {k: str(v) for k, v in log.items()}


# ---------------- reports ----------------
def _scope(c: Ctx, company_param: Optional[str]):
    with tx() as cur:
        if company_param == 'ALL' or (company_param is None and not c.cid):
            return [r['id'] for r in all_(cur, "SELECT id FROM company WHERE owner_id=%s ORDER BY id", c.boss)]
    return [c.cid]


# Every report by name, and who may see it. Anything needing 'accounting' is for the owner and bookkeeper. That includes the
# dashboard: it shows the bank balance, what customers owe and the profit, for every company.
REPORTS = {
    'dashboard': (reports.dashboard, 'accounting'), 'trial-balance': (reports.trial_balance, 'accounting'), 'profit-loss': (reports.profit_loss, 'accounting'),
    'balance-sheet': (reports.balance_sheet, 'accounting'), 'ageing': (reports.ageing, 'accounting'), 'supplier-statement': (reports.supplier_statement, 'accounting'),
    'customer-statement': (reports.customer_statement, 'receipts'), 'sales-by-item': (reports.sales_by_item, 'reports_sales'),
    'sales-by-customer': (reports.sales_by_customer, 'reports_sales'), 'stock-value': (reports.stock_value, 'reports_stock'), 'low-stock': (reports.low_stock, 'stock_view'),
    'stock-by-location': (reports.stock_by_location, 'reports_stock'),
}


def _report_options(q):
    """The choices a report takes, checked. Anything else in the address is ignored."""
    out = {}
    for k in ('as_at', 'date_from', 'date_to'):
        if q.get(k):
            try: out[k] = datetime.date.fromisoformat(q[k])
            except ValueError: raise Rule('That date is not valid.')
    if q.get('party'):
        if q['party'] not in ('customer', 'supplier'): raise Rule('Choose customers or suppliers.')
        out['party'] = q['party']
    if q.get('party_id'):
        if not re.fullmatch('[0-9]{1,9}', q['party_id']): raise Rule('Choose a customer or supplier.')
        out['party_id'] = int(q['party_id'])
    if q.get('location_id'):
        if not re.fullmatch('[0-9]{1,9}', q['location_id']): raise Rule('Choose a stock location.')
        out['location_id'] = int(q['location_id'])
    if q.get('category'): out['category'] = q['category'][:60]
    return out


@app.get('/api/reports/stock-by-location/xlsx')
def stock_by_location_file(request: Request, c: Ctx = Depends(ctx)):
    """The stock-by-location report as an Excel workbook, with the same choices as on screen."""
    import packfiles
    c.need('reports_stock'); limit('file', c.user['id'], 20, 10)
    scope = _scope(c, request.query_params.get('company'))
    with tx() as cur:
        d = reports.stock_by_location(cur, scope, **_report_options(request.query_params))
        names = [r['name'] for r in all_(cur, "SELECT name FROM company WHERE id = ANY(%s) ORDER BY id", scope)]
    data = packfiles.report_xlsx(' + '.join(names), reports.stock_by_location_sheet(d))
    return Response(data, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition': f'attachment; filename="Stock by location {d["as_at"]}.xlsx"', 'Cache-Control': 'no-store'})


@app.get('/api/reports/{name}')
def report(name: str, request: Request, c: Ctx = Depends(ctx)):
    fn, perm = REPORTS.get(name, (None, 'accounting'))
    c.need(perm); limit('report', c.user['id'], 120, 1)
    scope = _scope(c, request.query_params.get('company'))
    if name == 'pos-shifts':
        with tx() as cur:
            return [_shift_summary(cur, x) for x in all_(cur, "SELECT * FROM pos_shift WHERE company_id = ANY(%s) ORDER BY id DESC LIMIT 300", scope)]
    if not fn: raise HTTPException(404)
    p = _report_options(request.query_params)
    if name.endswith('-statement'): p.pop('party', None)
    with tx() as cur:
        out = fn(cur, scope, **p)
    if name == 'sales-by-item' and c.role not in SEES_COST:
        for r in out: r.pop('cost', None); r.pop('profit', None)
    return out


# ---------------- web app ----------------
DIST = os.path.join(os.path.dirname(__file__), '..', 'frontend', 'dist')
class BuiltFiles(StaticFiles):
    """The scripts and styles. A build puts a fingerprint of the content in each name, so a copy never goes out of date: browsers keep it
    (max-age), and so does Vercel's network (s-maxage; without it every visitor's download comes from this app, and some of them hang
    when several people open the page at once)."""
    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        if r.status_code in (200, 304): r.headers['Cache-Control'] = 'public, max-age=31536000, s-maxage=31536000, immutable'
        return r


if os.path.isdir(DIST):
    app.mount('/assets', BuiltFiles(directory=os.path.join(DIST, 'assets')), name='assets')

    _ROOT = os.path.realpath(DIST)

    @app.get('/{path:path}')
    def spa(path: str):
        if path == 'api' or path.startswith('api/') or path in ('docs', 'redoc', 'openapi.json'): raise HTTPException(404)
        # a real file (favicon, icons) if there is one inside dist, otherwise the app page (/admin, /sales, /pos, ...)
        f = os.path.realpath(os.path.join(DIST, path))
        ok_file = path and f.startswith(_ROOT + os.sep) and os.path.isfile(f)
        if ok_file and not f.endswith('index.html'):
            return FileResponse(f)                       # icons: their names never change, so browsers check for a new one each time
        # The page shell names the current script files, so browsers must never keep an old copy. Sent without ETag or
        # Last-Modified: Vercel gives every deployed file the same date, and the shell's size rarely changes, so a
        # date+size validator would answer "not modified" after a deployment and leave browsers on a page whose scripts are gone.
        with open(os.path.join(DIST, 'index.html'), 'rb') as fh:
            return Response(fh.read(), media_type='text/html', headers={'Cache-Control': 'no-store, max-age=0'})
