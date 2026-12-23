"""Set a user's password, or turn off two-step sign-in for someone who lost their phone and recovery codes.
usage:  python set_password.py <username>              (asks for the new password, nothing is echoed)
        python set_password.py --reset-mfa <username>  (an owner sets it up again at the next sign-in)
        python set_password.py --list                  (show the logins and their roles)
Each change ends that login's open sessions and is written to the audit trail.
Against Neon: set DATABASE_URL first."""
import getpass, os, sys
from db import tx, one, all_
import engine, passwords

if __name__ == '__main__':
    args = sys.argv[1:]
    if not (len(args) == 1 or (len(args) == 2 and args[0] == '--reset-mfa')) or args == ['--reset-mfa']:
        sys.exit(__doc__)
    with tx() as cur:
        cur.execute(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'migrations.sql')).read())
        if args[0] == '--list':
            for u in all_(cur, "SELECT username, full_name, role, active, mfa_on FROM app_user ORDER BY id"):
                print(f"{u['username']:10} {u['role']:12} {'two-step' if u['mfa_on'] else '':9} {u['full_name']}{'' if u['active'] else '  (inactive)'}")
            sys.exit(0)
        name = args[-1].lower()
        u = one(cur, "SELECT id FROM app_user WHERE username=%s", name)
        if not u:
            sys.exit(f"No user called {name}. Use --list to see them.")
        if args[0] == '--reset-mfa':
            cur.execute("UPDATE app_user SET mfa_on=false, mfa_nonce=NULL, mfa_key=NULL, mfa_last_step=0, mfa_recovery='{}' WHERE id=%s", (u['id'],))
            what, said = 'mfa_reset', f'Two-step sign-in is off for {name}.'
        else:
            pw = getpass.getpass('New password: ')
            bad = passwords.problem(pw, name)
            if bad: sys.exit(bad)
            if pw != getpass.getpass('Again: '): sys.exit('The two passwords are different.')
            cur.execute("UPDATE app_user SET password_hash=%s, must_change=false, password_expires=NULL WHERE id=%s", (passwords.hash_password(pw), u['id']))
            what, said = 'password_reset', f'Password changed for {name}.'
        cur.execute("DELETE FROM user_session WHERE user_id=%s", (u['id'],))
        engine.audit(cur, None, None, 'user', u['id'], what, {'by': 'set_password.py'})
        print(said, 'Anywhere they were signed in has been signed out.')
