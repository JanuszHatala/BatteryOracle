# BatteryOracle Synology NAS + Cloudflare Access + Watchtower Migration Guide

This runbook walks step by step through migrating BatteryOracle (and all local data: SQLite DB, raw `archives/`, ADB RSA keys, and `bugreports/`) from your local Docker environment to a **Synology DSM 7.x NAS**, exposing it through your existing **Cloudflare Tunnel (`cloudflared`)** protected by **Cloudflare Access (Zero Trust)**, and keeping it automatically updated with your existing **Watchtower** container.

---

## Architecture Summary

- **Internet traffic:** `User -> Cloudflare Edge + Access Policy -> existing cloudflared -> BatteryOracle:8088`
  - Every request arriving through Cloudflare must carry a valid RS256-signed JWT (`Cf-Access-Jwt-Assertion` header or `CF_Authorization` cookie), cryptographically verified against `https://<team>.cloudflareaccess.com/cdn-cgi/access/certs`.
- **Direct LAN traffic (fail-closed bypass):** `LAN browser (192.168.x.x) -> http://<NAS-LAN-IP>:8088`
  - Bypass is allowed **only** when **all** of these hold:
    1. `CF_ACCESS_BYPASS_LAN=true` and `CF_ACCESS_BYPASS_CIDRS` is non-empty.
    2. None of `Cf-Ray`, `Cf-Connecting-IP`, or `Cf-Access-Jwt-Assertion` headers are present (preventing `cloudflared` traffic on the same NAS from ever bypassing auth).
    3. The `Host` header does not match `CF_ACCESS_PUBLIC_HOSTS`.
    4. The direct client IP falls inside `CF_ACCESS_BYPASS_CIDRS`.
  - `/api/v1/health` is always unauthenticated for Docker and Watchtower healthchecks.
- **Auto-updates:** Watchtower monitors containers labeled `com.centurylinklabs.watchtower.enable=true` every 300 seconds (`WATCHTOWER_POLL_INTERVAL=300`) and cleans up old images (`WATCHTOWER_CLEANUP=true`).

---

## Step 1: Publish the Up-to-Date Image to GHCR

GitHub Actions (`.github/workflows/docker-publish.yml`) builds and pushes `ghcr.io/januszhatala/batteryoracle:latest` (`linux/amd64` + `linux/arm64`) **only from `main`**.

1. Push `feat/cloudflare-access-synology` and merge it into `main` via Pull Request.
2. Open GitHub -> **Actions** -> **Build and Publish Docker Image** and wait until the job completes green.
3. Verify the image tag exists on GitHub -> **Packages** -> `batteryoracle` (`latest`).
4. Note: `.github/workflows/cleanup-storage.yml` runs daily to delete Actions artifacts (>1 day), unused caches (>3 days), and old untagged GHCR digests (keeping the newest 5 untagged versions).

---

## Step 2: Prepare a Clean Local Data Snapshot (macOS)

Stop the local container first so SQLite flushes any open journal/WAL pages cleanly:

```bash
cd /Users/jh/DevWorkspaces/jh/ProjektyIT/Android/BatteryOracle
docker compose down
```

Verify database integrity and row counts:

```bash
sqlite3 data/battery_oracle.db "PRAGMA integrity_check;"
sqlite3 data/battery_oracle.db "SELECT COUNT(*) AS reports, COUNT(archive_path) AS with_archive FROM reports;"
```

Expected output: `ok` for integrity check, plus your report count (e.g. `89|10`).

---

## Step 3: Create Folders on Synology & Transfer Data

SSH into your Synology NAS (or create folders via File Station under `/volume1/docker/battery-oracle`):

```bash
ssh <synology-user>@<nas-ip> "mkdir -p /volume1/docker/battery-oracle/data/archives /volume1/docker/battery-oracle/data/adb /volume1/docker/battery-oracle/bugreports"
```

From macOS, sync `data/` (skipping `.bak.*`, `.DS_Store`, and empty `battery_history.db`) and `bugreports/`:

```bash
rsync -avh --progress \
  --exclude '*.bak.*' \
  --exclude '.DS_Store' \
  --exclude 'battery_history.db' \
  ./data/ <synology-user>@<nas-ip>:/volume1/docker/battery-oracle/data/

rsync -avh --progress \
  --exclude '.DS_Store' \
  ./bugreports/ <synology-user>@<nas-ip>:/volume1/docker/battery-oracle/bugreports/
```

Verify archive paths and permissions on the NAS:

- DB rows store container paths like `/app/data/archives/<hash>.zip`. Because `./data` is mounted to `/app/data`, all existing archive paths remain valid with **no SQL edits needed**.
- Ensure `data/adb` keys are readable/writable by the container (current image runs as `root`).

---

## Step 4: Configure Cloudflare Zero Trust (Tunnel + Access)

### 4.1 Add Public Hostname to Your Existing Tunnel

1. Go to **Cloudflare Zero Trust Dashboard** -> **Networks** -> **Tunnels** -> select your Synology tunnel -> **Configure** -> **Public Hostnames**.
2. Click **Add a public hostname**:
   - **Subdomain:** `battery` (or your chosen name)
   - **Domain:** `<yourdomain.com>`
   - **Service Type:** `HTTP`
   - **URL:**
     - **Preferred (shared Docker network):** `battery-oracle:8088`
     - **Alternative (host network / LAN IP):** `<NAS-LAN-IP>:8088`
3. Save the hostname.

### 4.2 Find Your Existing `cloudflared` Docker Network (Optional, Preferred)

On your Synology NAS:

```bash
docker inspect cloudflared --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{"\n"}}{{end}}'
```

If it prints a bridge network name (e.g. `cloudflare_default`), you can uncomment the `networks:` section at the bottom of `docker-compose.synology.yml` and replace `<cloudflared-network>` with that name. If it prints `host`, route the tunnel to `http://<NAS-LAN-IP>:8088` instead.

### 4.3 Create a Self-Hosted Access Application

1. Go to **Cloudflare Zero Trust Dashboard** -> **Access** -> **Applications** -> **Add an application** -> **Self-hosted**.
2. Configure:
   - **Application name:** `BatteryOracle`
   - **Session duration:** `24 hours` (or `7 days` for convenience)
   - **Application domain:** `battery.<yourdomain.com>`
3. Add an **Access Policy**:
   - **Policy name:** `Allowed Users`
   - **Action:** `Allow`
   - **Include rule:** `Emails` -> enter your admin email (and any additional allowed user emails).
4. Under **Settings** / **Overview**, copy these two values for your `.env`:
   - **Application Audience (AUD) Tag** -> `CF_ACCESS_AUD`
   - **Team Domain** (`<team>.cloudflareaccess.com` found in Zero Trust Settings -> Custom Pages / Team Domain) -> `CF_ACCESS_TEAM_DOMAIN`
5. Keep `CF_Authorization` cookie defaults (`HTTP Only` enabled, `SameSite=Lax`) so SPA `fetch(..., { credentials: 'same-origin' })` and SSE streams carry the cookie cleanly.

---

## Step 5: Create `.env` on Synology

Create `/volume1/docker/battery-oracle/.env` on the NAS (do **not** commit this file to git):

```env
# Image & Port
IMAGE=ghcr.io/januszhatala/batteryoracle:latest
HOST_PORT=8088

# ADB mode inside Synology container: local = direct Wireless ADB over LAN
ADB_CONNECTION_MODE=local

# Cloudflare Access JWT Verification
CF_ACCESS_ENABLED=true
CF_ACCESS_TEAM_DOMAIN=<your-team>.cloudflareaccess.com
CF_ACCESS_AUD=<your-application-audience-tag>
CF_ACCESS_ADMIN_EMAILS=<your-admin-email@example.com>
CF_ACCESS_ALLOWED_EMAILS=<your-admin-email@example.com>
CF_ACCESS_PUBLIC_HOSTS=battery.<yourdomain.com>
CF_ACCESS_JWKS_CACHE_SECONDS=300

# Direct LAN bypass (fail-closed: blocked whenever Cf-Ray / Cf-Connecting-IP / public Host is present)
CF_ACCESS_BYPASS_LAN=true
CF_ACCESS_BYPASS_CIDRS=192.168.1.0/24

# Optional LLM API keys (leave blank if configured inside the app DB Settings UI)
GEMINI_API_KEY=
OPENROUTER_API_KEY=
OPENAI_API_KEY=
```

> **Note:** Adjust `CF_ACCESS_BYPASS_CIDRS` to match your actual LAN subnet (for example `192.168.0.0/24` or `10.0.0.0/24`). To grant another person non-admin access, add their email to the Cloudflare Access Policy and to `CF_ACCESS_ALLOWED_EMAILS`, leaving them **out** of `CF_ACCESS_ADMIN_EMAILS`.

---

## Step 6: Deploy via Synology Container Manager

1. Open **Container Manager** in DSM -> **Project** -> **Create**.
2. Set:
   - **Project Name:** `battery-oracle`
   - **Path:** `/volume1/docker/battery-oracle`
   - **Source:** Upload `docker-compose.synology.yml` (or copy it to `/volume1/docker/battery-oracle/compose.yaml` first).
3. Click **Next** -> **Next** -> **Done**.
4. Wait until the container status becomes **Healthy** (usually ~15 seconds).

Check logs and data count on the NAS:

```bash
docker logs --tail 50 battery-oracle
docker exec battery-oracle sqlite3 /app/data/battery_oracle.db "SELECT COUNT(*) FROM reports;"
```

*(If `sqlite3` is not installed inside the container, use `docker exec battery-oracle python -c "import sqlite3; c=sqlite3.connect('/app/data/battery_oracle.db'); print(c.execute('SELECT COUNT(*) FROM reports').fetchone())"`.)*

---

## Step 7: Verify Watchtower Auto-Updates

Your existing Watchtower config already matches our label setup:

- `WATCHTOWER_LABEL_ENABLE=true` -> watches only containers with `com.centurylinklabs.watchtower.enable=true`
- `WATCHTOWER_CLEANUP=true` -> removes superseded images automatically
- `WATCHTOWER_POLL_INTERVAL=300` -> checks GHCR every 5 minutes

Verify Watchtower recognizes `battery-oracle`:

```bash
docker inspect battery-oracle --format '{{index .Config.Labels "com.centurylinklabs.watchtower.enable"}}'
# Expected output: true

docker logs --tail 30 watchtower
```

From now on, merging a PR into `main` triggers GitHub Actions to publish a new `:latest` image, and Watchtower automatically pulls and restarts `battery-oracle` within 5 minutes without touching `./data` or `./bugreports`.

---

## Step 8: Verify Wireless ADB Over LAN

Because `ADB_CONNECTION_MODE=local` and `./data/adb:/root/.android` is mounted:

1. From your LAN browser (or signed in as Admin via Cloudflare), open **Device Profile & Audit** (or ADB panel) and confirm mode is `local`.
2. Verify ADB sees your migrated RSA keys inside the container:
   ```bash
   docker exec battery-oracle ls -la /app/data/adb /root/.android
   ```
3. On your Android phone (on the same LAN), enable **Wireless debugging** and connect via `<phone-ip>:<port>` in the BatteryOracle UI or via:
   ```bash
   docker exec battery-oracle adb connect <phone-ip>:<port>
   ```

---

## Step 9: Post-Migration Security & Smoke-Test Checklist

Run every check below before decommissioning your local Docker setup:

1. **Healthcheck stays open:**
   ```bash
   curl -i http://<NAS-LAN-IP>:8088/api/v1/health
   # Expected: 200 OK {"status":"ok","version":"2.0.62"}
   ```
2. **Direct LAN bypass works:**
   Open `http://<NAS-LAN-IP>:8088` from a LAN device -> app loads directly showing a subtle **`LAN`** badge in the header and all migrated reports + archives.
3. **Fail-closed spoof test (CRITICAL):**
   Simulate traffic arriving from `cloudflared` (same LAN IP, with Cloudflare header, no JWT):
   ```bash
   curl -i -H "Cf-Ray: spoof-test" http://<NAS-LAN-IP>:8088/api/v1/reports
   # Expected: 401 Unauthorized {"detail":"Cloudflare Access authentication required."}

   curl -i -H "Host: battery.<yourdomain.com>" http://<NAS-LAN-IP>:8088/api/v1/reports
   # Expected: 401 Unauthorized
   ```
4. **Public internet gate works:**
   Open `https://battery.<yourdomain.com>` in an incognito window -> redirected to Cloudflare Access login screen.
5. **Verified identity & Sign Out:**
   Sign in with your admin email -> header displays your email, **`Admin`** badge, and Sign Out button (`/cdn-cgi/access/logout`).
6. **Non-admin RBAC (optional if inviting other users):**
   Sign in with a non-admin email -> reports load, **LLM & Prompts** button is hidden, and `GET /api/v1/settings` + `GET /api/v1/adb/status` return `403 Forbidden`.
7. **Archive readability:**
   Open a report with an attached raw archive and verify forensic/raw service inspection works.
