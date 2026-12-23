# BatteryOracle Synology NAS Migration Guide (ZIP Upload + LAN First + Cloudflare Access + Watchtower)

Step-by-step runbook for migrating BatteryOracle and all local data (`data/battery_oracle.db`, `data/archives/`, `data/adb/`, and `bugreports/`) to a **Synology DSM 7.x NAS** without `rsync`, verifying it on your **local network first**, and then exposing it through your existing **Cloudflare Tunnel (`cloudflared`)** protected by **Cloudflare Access (Zero Trust)** with automatic **Watchtower** updates.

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
- **Auto-updates:** Watchtower monitors containers labeled `com.centurylinklabs.watchtower.enable=true` every 300 seconds (`WATCHTOWER_POLL_INTERVAL=300`) and removes old images (`WATCHTOWER_CLEANUP=true`).

---

## Pre-Check: GitHub Image & Cleanup Permissions

1. **Image published:** `ghcr.io/januszhatala/batteryoracle:latest` (`linux/amd64` + `linux/arm64`) builds automatically from `main` via `.github/workflows/docker-publish.yml`.
2. **Optional GHCR cleanup permission** (for `.github/workflows/cleanup-storage.yml` to prune old untagged image digests, keeping the newest 5):
   - Open your **user Packages page** (not Repository Settings -> Actions):
     `https://github.com/JanuszHatala?tab=packages`
   - Click **`batteryoracle`** -> **Package settings** (bottom-right sidebar).
   - Under **Manage Actions access**, click **Add Repository**, pick **`JanuszHatala/BatteryOracle`**, and set the role to **Write**.

---

## Phase 1: Pack & Upload Local Data to Synology NAS (ZIP Method)

### 1.1 Stop Local Container & Verify SQLite Integrity (macOS)

```bash
cd /Users/jh/DevWorkspaces/jh/ProjektyIT/Android/BatteryOracle
docker compose down

sqlite3 data/battery_oracle.db "PRAGMA integrity_check;"
sqlite3 data/battery_oracle.db "SELECT COUNT(*) AS reports, COUNT(archive_path) AS with_archive FROM reports;"
```

Confirm `integrity_check` prints `ok` and note your counts (e.g. `89|10`).

### 1.2 Create a Clean ZIP Bundle (macOS)

This excludes stale `.bak.*` files, `.DS_Store`, macOS resource forks, and the empty `battery_history.db`:

```bash
cd /Users/jh/DevWorkspaces/jh/ProjektyIT/Android/BatteryOracle
zip -r battery-oracle-migration.zip data bugreports \
  -x "*.bak.*" "*.DS_Store" "*__MACOSX*" "data/battery_history.db"
```

Check the bundle size (expected ~950 MB) and contents:

```bash
ls -lh battery-oracle-migration.zip
```

*(If you want a quick upload without the raw 620 MB `bugreports/` fallback folder, omit `bugreports` from the `zip` command; active raw archives live inside `data/archives/`.)*

### 1.3 Upload & Extract on Synology NAS (File Station)

1. Open **DSM File Station**.
2. Navigate to `/docker/` and create a new folder named **`battery-oracle`** (`/volume1/docker/battery-oracle`).
3. Upload `battery-oracle-migration.zip` into `/docker/battery-oracle/`.
4. Right-click `battery-oracle-migration.zip` -> **Extract** -> **Extract Here**.
5. Verify the resulting structure inside `/docker/battery-oracle/`:
   ```text
   /volume1/docker/battery-oracle/
   ├── data/
   │   ├── adb/
   │   ├── archives/
   │   └── battery_oracle.db
   └── bugreports/
   ```
6. Delete `battery-oracle-migration.zip` from both the NAS and your Mac once extraction succeeds.

*(No SQL edits are needed: DB `archive_path` rows use `/app/data/archives/<hash>.zip`, which matches the container bind mount `./data:/app/data`.)*

---

## Phase 2: Deploy & Test on Synology NAS (Local Network Only First)

### 2.1 Create `/volume1/docker/battery-oracle/.env`

Create a file named `.env` in `/volume1/docker/battery-oracle/` (via File Station text editor or SSH). Keep Cloudflare Access **disabled** during initial LAN verification:

```env
IMAGE=ghcr.io/januszhatala/batteryoracle:latest
HOST_PORT=8088

# Valid modes: auto | host_bridge | local (direct Wireless ADB over LAN)
ADB_CONNECTION_MODE=local

# Disabled during Phase 2 LAN-only testing; set to true in Phase 4
CF_ACCESS_ENABLED=false
CF_ACCESS_TEAM_DOMAIN=
CF_ACCESS_AUD=
CF_ACCESS_ADMIN_EMAILS=
CF_ACCESS_ALLOWED_EMAILS=
CF_ACCESS_PUBLIC_HOSTS=
CF_ACCESS_JWKS_CACHE_SECONDS=300

# Direct LAN bypass (fail-closed once CF_ACCESS_ENABLED=true)
CF_ACCESS_BYPASS_LAN=true
CF_ACCESS_BYPASS_CIDRS=192.168.2.0/24

# Optional LLM API keys (leave blank if already saved in the migrated SQLite DB)
GEMINI_API_KEY=
OPENROUTER_API_KEY=
OPENAI_API_KEY=
```

*(Match `CF_ACCESS_BYPASS_CIDRS` to your LAN subnet: e.g., `192.168.2.0/24` when your NAS is `192.168.2.20`, or comma-separated `/24` subnets if clients connect from multiple VLANs such as `192.168.2.0/24,192.168.10.0/24`.)*

### 2.2 Deploy (CLI or Synology Container Manager)

Copy [docker-compose.synology.yml](../docker-compose.synology.yml) into `/volume1/docker/battery-oracle/compose.yaml`.

- **Option A - CLI (recommended):**
  ```bash
  cd /volume1/docker/battery-oracle
  docker compose up -d
  ```
- **Option B - Synology Container Manager UI:**
  1. Open **Container Manager** -> **Project** -> **Create**:
     - **Project Name:** `battery-oracle`
     - **Path:** `/docker/battery-oracle`
     - **Source:** Use existing `compose.yaml` (or upload `docker-compose.synology.yml`)
  2. Click **Next** -> **Next** -> **Done** and wait until status is **Healthy** (~15 seconds).

### 2.3 Verify Everything Locally on Your LAN

1. **Health endpoint:**
   ```bash
   curl -s http://<NAS-LAN-IP>:8088/api/v1/health
   # Expected: {"status":"ok","version":"2.0.63"}
   ```
2. **Migrated SQLite report & archive counts:**
   ```bash
   docker exec battery-oracle python -c "import sqlite3; c=sqlite3.connect('/app/data/battery_oracle.db'); print(c.execute('SELECT COUNT(*), COUNT(archive_path) FROM reports').fetchone())"
   ```
   Confirm counts match Phase 1 (`(89, 10)`).
3. **Browser check:** Open `http://<NAS-LAN-IP>:8088` on your LAN.
   - Verify all reports load cleanly.
   - Open a report with an attached archive to confirm raw forensics work.
   - Check **Device Profile & Audit** -> ADB mode is `local` (migrated keys in `/app/data/adb`).
4. **Watchtower label check:**
   ```bash
   docker inspect battery-oracle --format '{{index .Config.Labels "com.centurylinklabs.watchtower.enable"}}'
   # Expected: true
   docker logs --tail 20 watchtower
   ```
5. **Wireless ADB check (optional):**
   ```bash
   docker exec battery-oracle ls -la /app/data/adb /root/.android
   docker exec battery-oracle adb connect <phone-ip>:<port>
   ```

---

## Phase 3: Configure Cloudflare Tunnel & Zero Trust Access

### 3.1 Check Your Existing `cloudflared` Docker Network

On your Synology NAS (SSH):

```bash
docker inspect cloudflared --format '{{range $k,$v := .NetworkSettings.Networks}}{{$k}}{{"\n"}}{{end}}'
```

- **If it prints a bridge network name** (e.g., `cloudflare_default`):
  - Uncomment the `networks:` block at the bottom of `/volume1/docker/battery-oracle/compose.yaml` and replace `<cloudflared-network>` with that name.
  - Use tunnel target: `http://battery-oracle:8088`.
- **If it prints `host`:**
  - Leave `networks:` commented out.
  - Use tunnel target: `http://<NAS-LAN-IP>:8088`.

### 3.2 Add Public Hostname to Your Existing Tunnel

1. Open **Cloudflare Zero Trust Dashboard** -> **Networks** -> **Tunnels**.
2. Click your existing Synology tunnel -> **Configure** -> **Public Hostnames** -> **Add a public hostname**.
3. Set:
   - **Subdomain:** `battery` (or your chosen name)
   - **Domain:** `<yourdomain.com>`
   - **Service Type:** `HTTP`
   - **URL:** `battery-oracle:8088` (shared Docker network) **or** `<NAS-LAN-IP>:8088` (host network)
4. Click **Save hostname**.

### 3.3 Create a Self-Hosted Access Application

1. Open **Cloudflare Zero Trust Dashboard** -> **Access** -> **Applications** -> **Add an application** -> **Self-hosted**.
2. Configure:
   - **Application name:** `BatteryOracle`
   - **Session duration:** `24 hours` (or `7 days`)
   - **Application domain:** `battery.<yourdomain.com>`
3. Add an **Access Policy**:
   - **Policy name:** `Allowed Users`
   - **Action:** `Allow`
   - **Include rule:** `Emails` -> enter your admin email (and any additional allowed user emails).
4. Keep `CF_Authorization` cookie defaults (`HTTP Only` enabled, `SameSite=Lax`) so SPA `fetch(..., { credentials: 'same-origin' })` and SSE streams work seamlessly.
5. Copy these two values for Phase 4:
   - **Application Audience (AUD) Tag** (from the Access application overview/settings) -> `CF_ACCESS_AUD`
   - **Team Domain** (`<your-team>.cloudflareaccess.com`, under Zero Trust **Settings** -> **Custom Pages**) -> `CF_ACCESS_TEAM_DOMAIN`

---

## Phase 4: Enable Auth on NAS & Run Security Smoke Tests

### 4.1 Update `/volume1/docker/battery-oracle/.env`

```env
CF_ACCESS_ENABLED=true
CF_ACCESS_TEAM_DOMAIN=<your-team>.cloudflareaccess.com
CF_ACCESS_AUD=<your-application-audience-tag>
CF_ACCESS_ADMIN_EMAILS=<your-admin-email@example.com>
CF_ACCESS_ALLOWED_EMAILS=<your-admin-email@example.com>
CF_ACCESS_PUBLIC_HOSTS=battery.<yourdomain.com>
CF_ACCESS_BYPASS_LAN=true
CF_ACCESS_BYPASS_CIDRS=192.168.2.0/24
```

*(To add a non-admin user later, include their email in both the Cloudflare Access Policy and `CF_ACCESS_ALLOWED_EMAILS`, leaving them **out** of `CF_ACCESS_ADMIN_EMAILS`.)*

### 4.2 Recreate the Container

In **Container Manager** -> **Project** -> `battery-oracle` -> **Action** -> **Build** (or **Restart** after editing `.env` / `compose.yaml`), or via SSH:

```bash
cd /volume1/docker/battery-oracle && docker compose up -d
```

### 4.3 Security & End-to-End Verification Checklist

1. **Healthcheck stays open:**
   ```bash
   curl -i http://<NAS-LAN-IP>:8088/api/v1/health
   # Expected: HTTP/1.1 200 OK {"status":"ok","version":"2.0.63"}
   ```
2. **Direct LAN bypass works:**
   Open `http://<NAS-LAN-IP>:8088` from a LAN browser -> loads directly with a **`LAN`** badge in the header.
3. **Fail-closed spoof tests (critical):**
   ```bash
   # Simulates cloudflared arriving from NAS IP with Cloudflare header, no JWT
   curl -i -H "Cf-Ray: spoof-test" http://<NAS-LAN-IP>:8088/api/v1/reports
   # Expected: HTTP/1.1 401 Unauthorized

   # Simulates request targeting the public hostname without JWT
   curl -i -H "Host: battery.<yourdomain.com>" http://<NAS-LAN-IP>:8088/api/v1/reports
   # Expected: HTTP/1.1 401 Unauthorized
   ```
4. **Public internet gate:**
   Open `https://battery.<yourdomain.com>` in an incognito window -> redirected to Cloudflare Access login screen.
5. **Verified identity & Sign Out:**
   Sign in with your admin email -> header displays your email, **`Admin`** badge, and working Sign Out button (`/cdn-cgi/access/logout`).
6. **Non-admin RBAC (optional):**
   Sign in with a non-admin email -> reports load, **LLM & Prompts** button is hidden, and `GET /api/v1/settings` + `GET /api/v1/adb/status` return `403 Forbidden`.
