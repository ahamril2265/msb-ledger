"""Two-step sign-in with an authenticator app (TOTP, RFC 6238: SHA-1, 6 digits, 30 seconds, as every such app expects).

The app's secret is never stored: it is worked out from a random value on the login plus the server's MSB_SECRET, so a copy
of the database (or a backup file) is not enough to produce codes. The price: if MSB_SECRET changes, or the database moves
to a server with another one, two-step sign-in has to be set up again (python set_password.py --reset-mfa <username>).
Recovery codes are random (80 bits), work once, and only their hashes are kept."""
import base64, hashlib, hmac, secrets, struct, time
from urllib.parse import quote

STEP, DIGITS, WINDOW = 30, 6, 1            # one step either side allows for a phone clock that is a little off


def new_nonce():
    return secrets.token_hex(16)


def key_id(server_key: str):
    """Says which MSB_SECRET a login was set up under, without revealing it."""
    return hmac.new(server_key.encode(), b'msb-mfa-key-id', hashlib.sha256).hexdigest()[:16]


def secret(server_key: str, nonce: str) -> bytes:
    return hmac.new(server_key.encode(), b'msb-totp:' + nonce.encode(), hashlib.sha256).digest()[:20]


def code_at(key: bytes, step: int, digits=DIGITS):
    h = hmac.new(key, struct.pack('>Q', step), hashlib.sha1).digest()
    o = h[-1] & 15
    return str((struct.unpack('>I', h[o:o + 4])[0] & 0x7fffffff) % 10 ** digits).zfill(digits)


def match(key: bytes, code: str, last_step: int, now=None):
    """The time step a code belongs to, or None if it is wrong or not newer than the last one used (no code works twice)."""
    code = code.replace(' ', '')
    if len(code) != DIGITS or not code.isascii() or not code.isdigit(): return None
    step, found = int((time.time() if now is None else now) // STEP), None
    for s in range(step - WINDOW, step + WINDOW + 1):
        if hmac.compare_digest(code_at(key, s), code) and s > last_step: found = s
    return found


def recovery_hash(code: str):
    return hashlib.sha256(code.upper().replace('-', '').replace(' ', '').encode()).hexdigest()


def new_recovery_codes(n=10):
    out = []
    for _ in range(n):
        c = base64.b32encode(secrets.token_bytes(10)).decode()
        out.append('-'.join(c[i:i + 4] for i in range(0, 16, 4)))
    return out


def base32(key: bytes):
    return base64.b32encode(key).decode()


def uri(key: bytes, username: str, issuer='MSB Ledger'):
    return f'otpauth://totp/{quote(issuer)}:{quote(username)}?secret={base32(key)}&issuer={quote(issuer)}&algorithm=SHA1&digits={DIGITS}&period={STEP}'


def qr(text: str):
    """The QR code as an SVG path on a size x size grid (drawn by the page itself: the secret never goes to a QR service)."""
    from reportlab.graphics.barcode import qrencoder
    q = qrencoder.QRCode(None, qrencoder.QRErrorCorrectLevel.M)
    q.addData(text); q.make()
    n = q.getModuleCount()
    path = ''.join(f'M{x} {y}h1v1h-1z' for y in range(n) for x in range(n) if q.isDark(y, x))
    return {'size': n, 'path': path}
