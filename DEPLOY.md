# Deploying MSB Ledger to Vercel + Neon

**How it runs**
- **Vercel** runs the app as one FastAPI function (`backend/main.py`, set in `pyproject.toml`) that answers every address: the API and the web screens (`frontend/`, built during deployment).
- **Neon** holds the PostgreSQL database.
- **Importing from SQL Account and Peachtree stays on the office PC.** It needs Firebird and the company files, which Vercel doesn't have. Run it on the PC with `DATABASE_URL` pointing at Neon (the owner's direct string). The office *Re-import* button won't work on Vercel.
- Dates are kept on Brunei time (`MSB_TIMEZONE`, default `Asia/Brunei`), because Vercel and Neon run on UTC.

## Settings: `.env` locally, the dashboard on Vercel
- **On this PC:** settings live in `.env` in the project folder. Copy `.env.example` to `.env` and fill in what you need. Git ignores `.env`, so your Neon password never gets committed. Anything already set in the real environment wins over the file.
- **On Vercel:** there's no `.env` file. Enter the same names under **Project → Settings → Environment Variables** (step 5).

The commands below use `$env:...` for one-off runs. Putting the same values in `.env` works too.

## 1. Create the Neon database
1. In Neon, create a project in the region closest to your users (Singapore, `aws-ap-southeast-1`).
2. Copy two connection strings from **Connect**:
   - **Pooled** (host contains `-pooler`): for Vercel.
   - **Direct** (no `-pooler`): for loading data from the PC.

## 2. Load the data into Neon (on the office PC)
Pick one.

**For the demo / judges: empty start (current choice).** Wipes Neon completely: no companies and no logins. The first visit to `/admin` asks for the setup code (`MSB_SETUP_CODE`, step 5) and then opens the New Company Setup wizard; its last step creates the owner login, and the owner is then offered two-step sign-in with an authenticator app (recommended on the live site; *Not now* skips it). Without the code nobody can claim the empty system.
```powershell
$env:DATABASE_URL = [Net.NetworkCredential]::new("", (Read-Host -AsSecureString "Neon DIRECT connection string")).Password
cd E:\MSB\msb-ledger\backend; python seed_sample.py --empty --yes
```
Run it again any time to reset to an empty system. From the site, *Settings → Backup & reset → Reset everything* deletes the signed-in owner's own companies and logins (take a backup first). When no other owner is left, the system is empty again; if there are several, each owner resets their own, or use the command above.

**Sample data instead:** the same command without `--empty` fills Neon with two companies of made-up customers, products and three months of activity (takes about 25 minutes over the internet).

**A. Copy everything from this PC** (real data: not for the demo) (the imported data plus everything entered so far):
```powershell
powershell -ExecutionPolicy Bypass -File E:\MSB\msb-ledger\scripts\push_to_neon.ps1
```
It asks for Neon's direct connection string without showing it, then replaces the MSB Ledger tables in Neon with the local copy. The temporary copy on this PC is deleted at the end, also if something goes wrong.

**B. Import the real books fresh** (not for the demo):
```powershell
$env:DATABASE_URL = [Net.NetworkCredential]::new("", (Read-Host -AsSecureString "Neon DIRECT connection string")).Password
cd E:\MSB\msb-ledger\backend; python setup_db.py --reset; python copy_company.py ROCKWIN MUSTAWA
```
(Add `python seed_demo.py` if you want the demo activity.)

## 3. The limited database login (recommended)
Neon's own connection string can change and delete tables. The live site only needs rows, so give it a login that can do no more than that. On the office PC:
```powershell
$env:DATABASE_URL = [Net.NetworkCredential]::new("", (Read-Host -AsSecureString "Neon DIRECT connection string")).Password
cd E:\MSB\msb-ledger\backend; python migrate.py --app-role
```
The new connection string goes to your clipboard and isn't shown. Paste it into Vercel as `DATABASE_URL` (step 5). Keep Neon's own string for the commands in this guide only.

- **After an update that changes the database,** run the same commands with `python migrate.py` (without `--app-role`) before or right after pushing. If it's needed, the site says "The database needs an update first".
- **To change the limited login's password,** run it with `--app-role` again and paste the new string into Vercel.
- If you leave Neon's own string in Vercel, the site keeps updating the database by itself, as before.

## 4. Passwords and lost phones (on the PC, against Neon)
Generated logins get temporary passwords, shown once; they work for 24 hours and only to choose a new one. If the owner's ran out, set a new one here (12 characters or more). To set a new one, or to turn off two-step sign-in for an owner who lost both phone and recovery codes:
```powershell
$env:DATABASE_URL = [Net.NetworkCredential]::new("", (Read-Host -AsSecureString "Neon DIRECT connection string")).Password
cd E:\MSB\msb-ledger\backend; python set_password.py --list; python set_password.py owner
python set_password.py --reset-mfa owner
```

## 5. Deploy to Vercel
1. Push this repository to GitHub (private), then **Add New → Project** in Vercel and import it. Vercel reads `vercel.json`, so leave the build settings as they are.
2. Under **Settings → Environment Variables**, add:

| Variable | Value |
|---|---|
| `DATABASE_URL` | The limited login's connection string from step 3 (or Neon's **pooled** one) |
| `MSB_SECRET` | A long random string; the app refuses to start without it. Don't change it later: that signs everyone out and breaks their two-step codes. Make one in PowerShell: `-join ((1..48) | % { [char](Get-Random -Min 33 -Max 127) })` |
| `MSB_SETUP_CODE` | Another random string, 16+ characters: `[guid]::NewGuid().ToString('N')`. Asked for each time someone creates a company from the start screen, because that also creates its owner's login. Without it, no company can be created there. Give it only to people who may add a company |
| `MSB_POS_COMPANY` | `MUSTAWA` (optional, that's the default) |

   Or use Vercel's Neon integration, which adds `DATABASE_URL` for you.
3. Deploy. If a setting is missing, every page says which one. Then open `https://<your-app>.vercel.app/` and check `/admin`, `/sales` and `/pos`.

## Updating packages
Every package is pinned to one exact version, so each deployment installs the same thing. Look for security updates now and then:
```powershell
cd E:\MSB\msb-ledger; uvx pip-audit -r requirements.txt --no-deps --disable-pip
```
```powershell
cd E:\MSB\msb-ledger\frontend; npm audit
```
To update a Python package, change its version in **both** `requirements.txt` and `pyproject.toml` (a test checks that they match), run `pip install -r requirements-pc.txt`, run the tests, then push.

## What's in the repository
| File | Purpose |
|---|---|
| `pyproject.toml` | Python packages, and `[tool.vercel] entrypoint = "backend.main:app"` |
| `vercel.json` | Builds the web screens, and keeps bulky files (node_modules, sources, tests) out of the function |
| `requirements.txt` | The same Python packages and versions |
| `requirements-pc.txt` | Those plus what only a PC needs: the local server, the tests, the SQL Account importer |
| `.vercelignore` | Keeps the local database, `.env` and build output out of uploads |
| `.env.example` | Every setting with its default; copy to `.env` locally |
| `scripts/push_to_neon.ps1` | Copies the local database into Neon |
| `backend/migrate.py` | Brings the database up to date; creates the limited login |
| `backend/printing.py` | Checks and stores letterheads and print templates |
| `backend/set_password.py` | Sets a login's password, or resets its two-step sign-in |

The local database (`data/`) and the company files are never committed or uploaded.
