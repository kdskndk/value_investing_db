# Running the screener on another machine

The scheduled job needs **one secret**: the Supabase database connection string.
Nothing else is signed in on that machine:

| Piece | Where it runs | What it needs |
|---|---|---|
| Screener + upload | this machine, on a schedule | Docker, `con_string_supabase.txt` |
| Web dashboard | Vercel | builds from GitHub; env vars set once in Vercel |
| Supabase MCP for Claude | optional, only where you use Claude Code | browser sign-in via `/mcp` |

A browser sign-in (OAuth) cannot run unattended, so the job uses the connection
string instead.

## 1. Install

- Docker with Compose (Linux: Docker Engine; Windows: Docker Desktop with WSL integration).
- `git clone git@github.com:kdskndk/value_investing_db.git && cd value_investing_db`

## 2. Fill in the templates

| Copy | to | Fill in |
|---|---|---|
| `con_string_supabase.txt.example` | `con_string_supabase.txt` | Supabase → **Connect** → **Direct** tab → method **Session pooler**; replace the password. Keep it on one line. |
| `.env.example` | `.env` | only if `id -u` / `id -g` are not 1000 |

Both copies are git-ignored and kept out of the Docker image. Restrict the secret:
`chmod 600 con_string_supabase.txt`.

## 3. Test

```bash
scripts/run.sh daily     # first time: no universe yet, so it does the weekly run (hours)
```

Logs go to `results/logs/`. The upload refuses to replace the table when more
than half the stocks failed, so a run blocked by Yahoo leaves the old data.

## 4. Schedule

- **Linux / WSL with cron:** see `scripts/crontab.example`. On WSL, cron only
  runs while WSL is running; use the Windows option below instead.
- **Windows (Task Scheduler):** create two tasks running
  `wsl.exe -d Ubuntu -- /home/YOU/value_investing_db/scripts/run.sh daily`
  (weekdays, 23:30) and `... run.sh weekly` (Saturday, 06:00).
  Tick "Run whether user is logged on or not", and keep Docker Desktop running.

| Run | What it does | Time |
|---|---|---|
| daily | reuses the cached financial statements, fetches the latest close for every stock in `results/universe.txt` in batches, re-scores, uploads | minutes |
| weekly | rebuilds the universe from `scripts/markets.conf`, re-downloads statements older than 6 days, re-scores, uploads | hours |

The daily run depends on the `cache/` folder the weekly run fills, so both must
run on the same machine.
