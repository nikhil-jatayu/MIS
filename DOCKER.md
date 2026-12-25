# On-premise Docker deployment

This runs the whole MIS stack (PostgreSQL, FastAPI backend, Next.js frontend and
an Nginx reverse proxy) on a single server PC with Docker Desktop. Everything is
exposed on **port 80** so the app is reachable at `http://<server-ip>`.

## Files added

| File | Purpose |
| --- | --- |
| `docker-compose.yml` | Defines the `db`, `backend`, `frontend` and `proxy` services, volumes and restart policy. |
| `backend/Dockerfile` | Builds the API image and applies Alembic migrations on every start. |
| `frontend/Dockerfile` | Builds the Next.js production image. |
| `backend/.dockerignore`, `frontend/.dockerignore` | Keep local caches/venv/node_modules out of the build. |
| `deploy/nginx.conf` | Serves the frontend and proxies `/api`, `/health`, `/docs`, `/openapi.json` to the backend. |
| `.github/workflows/ci-cd.yml` | GitHub Actions: lint/test on every push and PR, deploy on pushes to `main` via the on-prem runner. |

## 1. First start

From the repository root:

```powershell
docker compose up -d --build
```

Check that all four containers are running:

```powershell
docker compose ps
docker compose logs -f backend
```

Open `http://localhost` (or `http://<server-ip>`) and sign in with the seeded
super-admin accounts (`ashmant@jatayues.com` / `Ashmant@123` or
`ratna@jatayues.com` / `Ratna@123`). Both are forced to change the password on
first sign-in.

## 2. Autostart on server boot

1. In Docker Desktop open **Settings → General** and enable
   **Start Docker Desktop when you sign in to your computer**.
2. Keep `restart: unless-stopped` on the services (already set in
   `docker-compose.yml`). When the Docker engine starts, Compose restarts the
   four containers in dependency order (database first, then backend, frontend,
   proxy).

Start-up order is handled by `depends_on` + the database healthcheck, and the
backend applies pending migrations before it starts serving.

> Docker Desktop starts with the Windows user session. If the server PC must
> boot unattended, enable automatic sign-in for that Windows account.

## 3. Access from other devices on the network

1. Find the server IPv4 address: `ipconfig` → *IPv4 Address*.
2. Allow inbound TCP for the chosen host port (`80` by default) in Windows
   Firewall (Docker Desktop normally prompts on first start). If not:
   ```powershell
   New-NetFirewallRule -DisplayName "MIS HTTP" -Direction Inbound -Protocol TCP -LocalPort 80 -Action Allow
   ```
3. Open `http://<server-ip>` from any PC on the same network.

If port 80 is already reserved by Windows/IIS, use another host port and open
that port instead (`HTTP_PORT=8080` → `http://<server-ip>:8080`). Add the value
to the root `.env` so it persists across restarts:

```
HTTP_PORT=8080
```

```powershell
docker compose up -d
```

Before choosing a port, check that nothing else is listening on it:

```powershell
Get-NetTCPConnection -LocalPort 8080 -State Listen
```

> A different program already bound to `0.0.0.0:<port>` will intercept requests
> from other devices while `http://localhost:<port>` may still work (localhost can
> resolve to the IPv6 listener). If `/health` from another device shows a
> different `Server:` header than `nginx`, pick a free port.

No IP is compiled into the frontend: it calls the API on its own origin
(`NEXT_PUBLIC_API_URL=/`) and Nginx routes `/api/*` to the backend. The app keeps
working if the server IP changes.

## 4. Configuration overrides

Optional values can be set as environment variables before the first start (for
example in a root `.env` file, which Compose reads automatically):

| Variable | Default | Notes |
| --- | --- | --- |
| `POSTGRES_PASSWORD` | `MISlocal2026` | Used by Postgres and the backend connection URL. Use only URL-safe characters; otherwise URL-encode it in `DATABASE_URL`. |
| `JWT_SECRET_KEY` | built-in random string | Override with a long random secret. Changing it invalidates existing sessions. |
| `HTTP_PORT` | `80` | Host port for the app. Set it only if port 80 is already taken (for example `HTTP_PORT=8080` → `http://<server-ip>:8080`). Put it in the root `.env` so it survives restarts. |

Example root `.env` entries:

```
POSTGRES_PASSWORD=MySafePassword2026
JWT_SECRET_KEY=<long-random-secret>
```

> `POSTGRES_PASSWORD` is applied only when the database volume is first created.
> If you change it later, either keep the old password or reset the volume (see
> below) and the database starts empty.

## 5. Operations

```powershell
# Follow logs
docker compose logs -f

# Stop / start without deleting data
docker compose stop
docker compose start

# Rebuild after code changes
docker compose up -d --build

# Database backup / restore
docker exec mis-db pg_dump -U mis MIS > mis-backup.sql
Get-Content mis-backup.sql | docker exec -i mis-db psql -U mis -d MIS

# Remove everything, including the database and uploaded files
docker compose down -v
```

Data is stored in the Docker volumes `mis_db_data` (PostgreSQL) and
`mis_uploads` (attachments), so it survives container rebuilds and restarts.

## 6. CI/CD (GitHub Actions)

`.github/workflows/ci-cd.yml` has three jobs:

1. **Backend** — `ruff check` + `pytest` against a temporary `postgres:17` service.
2. **Frontend** — `npm run lint`, `npm run typecheck`, `npm run build`.
3. **Deploy** — only on pushes to `main` (or a manual run on `main`). Runs on the
   self-hosted runner, executes `docker compose up -d --build`, then polls
   `http://127.0.0.1/health` through the proxy and fails if the stack does not
   become healthy.

### One-time runner setup on the server

1. On GitHub: **Settings → Actions → Runners → New self-hosted runner →
   Windows**, then follow the shown `config.cmd` command and add the label
   `mis-server`:
   ```powershell
   .\config.cmd --url https://github.com/<owner>/<repo> --token <token> --labels mis-server
   ```
2. Start it with `run.cmd` in the **same signed-in Windows session that runs
   Docker Desktop** (Docker Desktop is per-user; a runner installed as a Windows
   service under `SYSTEM` has no access to it).
3. Put the optional root `.env` (`HTTP_PORT`, `POSTGRES_PASSWORD`, ...) in the
   runner's work folder — `...\_work\MIS\MIS` — so Compose picks it up. The
   deploy job checks out with `clean: false`, so this `.env` survives every
   deploy. That folder is the copy Compose builds and runs from.

After that, a push to `main` runs the tests and redeploys automatically; PRs run
CI only.

## 7. Email notifications

The backend sends three kinds of email through an internal SMTP relay:

- password-reset links ("Forgot password" on the login page)
- password-change confirmations (self-service, reset link, and admin reset)
- one daily digest per recipient for **escalated** project alerts

Email is optional: when `SMTP_HOST` or `SMTP_FROM_EMAIL` is empty, delivery is
skipped and the app works normally.

Add these to the root `.env` (Compose reads it) and restart the backend:

```
FRONTEND_BASE_URL=http://192.168.0.72
CORS_ORIGINS=http://localhost,http://127.0.0.1,http://192.168.0.72
SMTP_HOST=mail.jatayues.local
SMTP_PORT=25
SMTP_FROM_EMAIL=mis@jatayues.com
SMTP_FROM_NAME=MIS
```

- Relay on the same Windows PC: `SMTP_HOST=host.docker.internal`.
- Relay elsewhere on the LAN: use its hostname or IP.
- If the relay requires authentication, set `SMTP_USERNAME`/`SMTP_PASSWORD` and
  enable exactly one of `SMTP_STARTTLS=true` or `SMTP_USE_SSL=true`.
- `FRONTEND_BASE_URL` is the URL users open; include the port if `HTTP_PORT` is
  not 80 (e.g. `http://192.168.0.72:8080`).
- `CORS_ORIGINS` must include the exact origin users open in their browser,
  including any non-default port. Omit the path and trailing slash.
- Set `COOKIE_SECURE=true` when users access MIS over HTTPS.

```powershell
docker compose up -d backend
```

Verify with "Forgot password" on the login page. The alert digest is sent right
after the daily Time Counter run (`SCHEDULER_INTERVAL_MINUTES`, default 1440) and
retries failed deliveries on the next run; standard (non-escalated) alerts stay
in-app only.
