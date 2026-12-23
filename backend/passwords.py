"""Passwords: the rules for choosing one, how they are stored, and the temporary ones the system hands out."""
import base64, hashlib, secrets
import bcrypt

ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'          # no look-alikes (0/o, 1/i/l), so it can be read out or typed on a till
MIN_LENGTH, MAX_LENGTH = 12, 200
TEMP_HOURS = 24                                      # a temporary password works this long, and only to choose a new one

# Earlier versions gave every sample login this one published password. It never signs anyone in any more, including on
# logins made back then (or restored from an old backup): the owner sets a new password under Users & logins.
RETIRED = {'demo123'}


def new_password():
    """For example k7mq-x3fp-9dwt (about 59 bits)."""
    return '-'.join(''.join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))


def problem(password, username='', *names):
    """Why this password can't be used, or None. zxcvbn compares it with lists of leaked and common passwords, names, words,
    dates and keyboard patterns, and estimates how many guesses it would take; it runs here, nothing is sent anywhere."""
    from zxcvbn import zxcvbn
    if len(password) < MIN_LENGTH: return f'Password: at least {MIN_LENGTH} characters. Three or four unrelated words work well.'
    if len(password) > MAX_LENGTH: return f'Password: at most {MAX_LENGTH} characters.'
    if username and username.lower() in password.lower(): return 'The password must not contain the username.'
    own = [w for n in (username, *names, 'msb ledger') if n for w in (n, ''.join(n.split()), *n.split())]
    if password.lower() in RETIRED or zxcvbn(password[:72], user_inputs=own)['score'] < 3:
        return 'That password is too easy to guess (a common password, a name, or a pattern). Try three or four unrelated words.'
    return None


def _prep(password):
    """bcrypt reads 72 bytes at most and no zero bytes; longer passphrases are hashed first so that every character counts."""
    b = password.encode()
    return base64.b64encode(hashlib.sha256(b).digest()) if len(b) > 72 or b'\0' in b else b


def hash_password(password):
    return bcrypt.hashpw(_prep(password), bcrypt.gensalt()).decode()


_NOBODY = hash_password(secrets.token_urlsafe(24))


def matches(password, stored):
    """stored=None (no such login, or switched off) does the same work and says no, so the time taken reveals nothing."""
    ok = bcrypt.checkpw(_prep(password), (stored or _NOBODY).encode())
    return ok and stored is not None and password not in RETIRED
