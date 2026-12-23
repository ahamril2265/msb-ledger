"""Passwords the system hands out. Every generated login gets its own random one, shown once and stored only as a hash."""
import secrets

ALPHABET = 'abcdefghjkmnpqrstuvwxyz23456789'          # no look-alikes (0/o, 1/i/l), so it can be read out or typed on a till

# Earlier versions gave every sample login this one published password. It never signs anyone in any more, including on
# logins made back then (or restored from an old backup): the owner sets a new password under Users & logins.
RETIRED = {'demo123'}


def new_password():
    """For example k7mq-x3fp-9dwt (about 59 bits)."""
    return '-'.join(''.join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))
