# Deploying MSB Ledger to Vercel + Neon

**How it runs**
- **Vercel** serves the web screens (`frontend/`, built with `npm run build`) and runs the API (`backend/`) as one Python function, `api/index.py`.
- **Neon** holds the PostgreSQL database.
- **Importing from SQL Account and Peachtree stays on the office PC.** It needs Firebird and the company files, which Vercel doesn't have. Run it on the PC with `DATABASE_URL` pointing at Neon. The office *Re-import* button won't work on Vercel.
- Dates are kept on Brunei time (`MSB_TIMEZONE`, default `Asia/Brunei`), because Vercel and Neon run on UTC.

## Settings: `.env` locally, the dashboard on Vercel
- **On this PC:** settings live in `.env` in the project folder. Copy `.env.example` to `.env` and fill in what you need. Git ignores `.env`, so your Neon password never gets committed. Anything already set in the real environment wins over the file.
- **On Vercel:** there's no `.env` file. Enter the same names under **Project → Settings → Environment Variables** (step 4).

The commands below use `$env:...` for one-off runs. Putting the same values in `.env` works too.

## 1. Create the Neon database
1. In Neon, create a project in the region closest to your users (Singapore, `aws-ap-southeast-1`).
2. Copy two connection strings from **Connect**:
   - **Pooled** (host contains `-pooler`): for Vercel.
   - **Direct** (no `-pooler`): for loading data from the PC.

## 2. Load the data into Neon (on the office PC)
Pick one.

**A. Copy everything from this PC** (the imported data plus everything entered so far):
```powershell
$env:NEON_URL = "<direct connection string>"
powershell -ExecutionPolicy Bypass -File E:\MSB\msb-ledger\scripts\push_to_neon.ps1
```
This replaces the MSB Ledger tables in Neon with the local copy.

**B. Start fresh in Neon** (import from the old systems, no demo activity):
```powershell
$env:DATABASE_URL = "<direct connection string>"
cd E:\MSB\msb-ledger\backend; python setup_db.py --reset; python copy_company.py ROCKWIN MUSTAWA
```
(Add `python seed_demo.py` if you want the demo activity.)

## 3. Set real passwords (on the PC, against Neon)
Every login starts with the demo password. Change at least the ones you'll use:
```powershell
$env:DATABASE_URL = "<direct connection string>"
cd E:\MSB\msb-ledger\backend; python set_password.py --list; python set_password.py owner
```

## 4. Deploy to Vercel
1. Push this repository to GitHub (private), then **Add New → Project** in Vercel and import it. Vercel reads `vercel.json`, so leave the build settings as they are.
2. Under **Settings → Environment Variables**, add:

| Variable | Value |
|---|---|
| `DATABASE_URL` | The Neon **pooled** connection string |
| `MSB_SECRET` | A long random string; the app refuses to start without it. Make one in PowerShell: `-join ((1..48) | % { [char](Get-Random -Min 33 -Max 127) })` |
| `MSB_POS_COMPANY` | `MUSTAWA` (optional, that's the default) |

   Or use Vercel's Neon integration, which adds `DATABASE_URL` for you.
3. Deploy. Then open `https://<your-app>.vercel.app/` and check `/admin`, `/sales` and `/pos`.

## What's in the repository
| File | Purpose |
|---|---|
| `vercel.json` | Build command, output folder, the API function, and routes so `/admin`, `/sales`, `/pos` reach the app |
| `api/index.py` | Vercel's entry point; loads the FastAPI app from `backend/` |
| `requirements.txt` | Python packages for the function |
| `.vercelignore` | Keeps the local database, `.env` and build output out of uploads |
| `.env.example` | Every setting with its default; copy to `.env` locally |
| `scripts/push_to_neon.ps1` | Copies the local database into Neon |
| `backend/set_password.py` | Sets a login's password |

The local database (`data/`) and the company files are never committed or uploaded.
