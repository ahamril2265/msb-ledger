"""Set a user's password (every demo login starts with the demo password).
usage:  python set_password.py <username>            (asks for the new password, nothing is echoed)
        python set_password.py --list                (show the logins and their roles)
Against Neon: set DATABASE_URL first."""
import getpass, sys
import bcrypt
from db import tx, one, all_

if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    with tx() as cur:
        if sys.argv[1] == '--list':
            for u in all_(cur, "SELECT username, full_name, role, active FROM app_user ORDER BY id"):
                print(f"{u['username']:10} {u['role']:12} {u['full_name']}{'' if u['active'] else '  (inactive)'}")
            sys.exit(0)
        u = one(cur, "SELECT id FROM app_user WHERE username=%s", sys.argv[1].lower())
        if not u:
            sys.exit(f"No user called {sys.argv[1]}. Use --list to see them.")
        pw = getpass.getpass('New password: ')
        if len(pw) < 8 or pw != getpass.getpass('Again: '):
            sys.exit('Passwords must match and be at least 8 characters.')
        cur.execute("UPDATE app_user SET password_hash=%s WHERE id=%s", (bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode(), u['id']))
        cur.execute("DELETE FROM user_session WHERE user_id=%s", (u['id'],))
        print(f"Password changed for {sys.argv[1]}. Anywhere they were signed in has been signed out.")
