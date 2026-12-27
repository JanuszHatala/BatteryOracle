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

## Phase 3: Configure Cloudflare One (One-Time PIN + Google Authenticator MFA, Optional Google Login)

> **Important - Does this affect my other `hatala.online` services?**
> No. Every Access rule in Step 3.4 is scoped **strictly** to `batteryoracle.hatala.online` (subdomain `batteryoracle` + domain `hatala.online`). Do **not** use `*.hatala.online`, do **not** use the apex `hatala.online`, and do **not** turn on org-wide global MFA enforcement for other applications. All your other subdomains on `hatala.online` remain completely unchanged.

### 3.1 What Is a Cloudflare "Team Name" / "Team Domain" & How to Find It

Your Cloudflare One dashboard URL looks like:
`https://dash.cloudflare.com/<account-id>/one/overview/get-started`

- The 32-character hex segment (`<account-id>`) is your **Cloudflare Account ID** (NOT your team name).
- Your **Team Name** is the human-readable identifier you chose when activating Cloudflare One / Zero Trust. Together with `.cloudflareaccess.com`, it forms your **Team Domain**: `<your-team>.cloudflareaccess.com` (for example, `hatala.cloudflareaccess.com`).

Where to see it in the current **Cloudflare One** UI (either place works):
- **Zero Trust -> Access controls -> Access settings** -> top card **Manage your App Launcher** (prints `https://<your-team>.cloudflareaccess.com`), **or**
- Left sidebar -> **Settings** -> **Team name and domain** (or **Custom Pages**).

*(Since you already added the tunnel hostname `batteryoracle.hatala.online`, skip creating it. To inspect tunnels later, open **Networking** / **Networks -> Tunnels** in the left sidebar.)*

### 3.2 Enable Independent MFA (Google Authenticator / TOTP)

Cloudflare One supports **Independent MFA** (TOTP authenticator apps such as **Google Authenticator**, Authy, or 1Password) on the Free plan, independent of your login provider.

1. In **Cloudflare One** (`https://dash.cloudflare.com/<account-id>/one/overview/get-started`), open the left sidebar:
   **Zero Trust -> Access controls -> Access settings**
2. Scroll to **Allow multi-factor authentication (MFA)**.
3. Under **MFA methods**, toggle **Authenticator application** to **On**.
   *(Notice the helper note right there: "Your users must enroll allowed MFA devices using the Account page on the App Launcher." Step 3.3 below enables that page.)*
4. Set your preferred **Authentication duration** (e.g., `24 hours`).
5. **Do not** force org-wide MFA globally if other `hatala.online` apps should stay unaffected; enforce MFA strictly on the `BatteryOracle` policy in Step 3.4.
6. Click **Save**.

### 3.3 Enable the App Launcher (Critical - Prevents `#/NoAuth` Lockout)

If you skip this step, enrolling Google Authenticator redirects to `https://<your-team>.cloudflareaccess.com/#/NoAuth` with:
*"Please contact your administrator to enable the Access App Launcher application for your organization."*

1. Still on **Zero Trust -> Access controls -> Access settings**, click the blue **`Manage`** button on the **Manage your App Launcher** card.
2. Create a **separate** Allow policy specifically for the App Launcher:
   - **Policy name:** `App Launcher Users`
   - **Action:** `Allow`
   - **Include -> Emails:** enter your allowed email address(es).
   - **Authentication / MFA:** leave **off / not required**!
   > **Warning:** Do **NOT** reuse your MFA-enforced `BatteryOracle Allowed Users` policy on the App Launcher. Doing so creates a chicken-and-egg lockout (requiring an enrolled Authenticator app just to open the page where you enroll or replace your Authenticator app).
3. Keep **One-time PIN** enabled under login methods (you can add Google later without removing One-time PIN).
4. Click **Save**.

### 3.4 Create a Self-Hosted Access Application Strictly for `batteryoracle.hatala.online`

1. In **Cloudflare One**, open the left sidebar:
   **Zero Trust -> Access controls -> Applications**
2. Click **Add an application** -> select **Self-hosted**.
3. **Application configuration** (strictly one subdomain):
   - **Application name:** `BatteryOracle`
   - **Session Duration:** `24 hours` (or `7 days`)
   - **Public hostname:**
     - **Subdomain:** `batteryoracle` *(exact subdomain, do NOT leave empty and do NOT use `*`)*
     - **Domain:** `hatala.online`
     - **Path:** leave blank (protects the entire app, including `/api/v1/*`)
4. **Identity providers / Login methods** (under **Authentication**):
   - Confirm **One-time PIN** is enabled (if you later add Google in Step 3.6, uncheck *Accept all available identity providers* and check **One-time PIN** and/or **Google** explicitly).
5. **Create a dedicated Access Policy** (only allowed emails + required MFA):
   - **Policy name:** `BatteryOracle Allowed Users`
   - **Action:** `Allow`
   - **Session duration:** `Same as application session timeout`
   - **Include -> Emails:** enter your exact allowed email(s).
   - **Authentication -> Multi-factor authentication (MFA):** select **Customize MFA settings**, set **MFA method:** `Authenticator application`, and **Duration:** `24 hours`.
6. Keep `CF_Authorization` cookie defaults (**HTTP Only** enabled, **SameSite = Lax**) so SPA `fetch(..., { credentials: 'same-origin' })` and SSE streams work seamlessly.
7. Click **Save** / **Add application**.
8. **Copy your Application Audience (AUD) Tag:** open **Access controls -> Applications -> `BatteryOracle` -> Edit -> Additional settings** (or **Overview -> Basic Information**) and copy the hex **Application Audience (AUD) Tag** (`CF_ACCESS_AUD`).

### 3.5 Enroll Google Authenticator & Verify Login

1. Open `https://<your-team>.cloudflareaccess.com` (e.g., `https://hatala.cloudflareaccess.com`) in your browser.
2. Sign in with **One-time PIN** (6-digit code sent to your email).
3. Open the **Account** page -> **Add MFA device** / **Authenticator application** -> scan the QR code in **Google Authenticator** and verify the 6-digit code.
4. Open `https://batteryoracle.hatala.online` in an incognito window:
   - Sign in with **One-time PIN** -> enter your **Google Authenticator** 6-digit code -> confirm you land in BatteryOracle.

### 3.6 (Optional) Add Google Login (OAuth 2.0)

Leave this skipped while using **One-time PIN + Authenticator application**. Follow it later if you want a **Sign in with Google** button alongside or replacing One-time PIN.

#### A. Create an OAuth 2.0 Web Client in Google Cloud Console

1. Open [Google Cloud Console](https://console.cloud.google.com/) and select or create a project (e.g., `cloudflare-access-auth`).
2. Open **Google Auth Platform** (previously under *APIs & Services -> OAuth consent screen*):
   - **Branding:** App name (e.g., `BatteryOracle Access`), support email, developer contact email -> **Save**.
   - **Audience:** Select **External** -> keep status as **Testing** -> under **Test users**, add every allowed Google/Gmail address.
3. Go to **Clients -> + Create client**:
   - **Application type:** `Web application`
   - **Name:** `Cloudflare Access - BatteryOracle`
   - **Authorized JavaScript origins:** `https://<your-team>.cloudflareaccess.com`
   - **Authorized redirect URIs:** `https://<your-team>.cloudflareaccess.com/cdn-cgi/access/callback` (exact path, no trailing slash)
4. Click **Create** and copy the **Client ID** and **Client secret**.

*(Also keep **2-Step Verification** enabled on your Google Account itself.)*

#### B. Add Google as an Identity Provider in Cloudflare One

1. In **Cloudflare One**, open **Integrations -> Identity providers -> Add new identity provider -> Google** (choose **Google**, not *Google Workspace*, for personal `@gmail.com` accounts).
2. Paste your **Client ID** and **Client secret** -> **Save** -> click **Test** to verify the handshake.
3. On **Access controls -> Applications -> `BatteryOracle` -> Edit -> Authentication**, select **Google** alongside or instead of **One-time PIN**.

---

## Phase 4: Enable Cryptographic Verification on Synology & Smoke Test

### How Synology Double-Verifies Allowed Accounts

Even after Cloudflare Access blocks unauthorized visitors at the edge, BatteryOracle on your Synology NAS **independently verifies every request** arriving via Cloudflare (`Cf-Ray` / `Cf-Connecting-IP` / `Cf-Access-Jwt-Assertion` or `Host: batteryoracle.hatala.online`):

1. Validates the **RS256 signature** of the `Cf-Access-Jwt-Assertion` header / `CF_Authorization` cookie against Cloudflare's public JWKS (`https://hatala.cloudflareaccess.com/cdn-cgi/access/certs`).
2. Checks `iss` matches `https://hatala.cloudflareaccess.com`, `aud` matches `CF_ACCESS_AUD`, and `exp` is unexpired.
3. Checks the verified `email` claim is explicitly inside **`CF_ACCESS_ALLOWED_EMAILS`** (returns `403 Forbidden` otherwise).
4. Grants **Admin** privileges (Settings, LLM API keys, ADB) only to emails in **`CF_ACCESS_ADMIN_EMAILS`**; any other allowed email gets `user` role (`403` on `/api/v1/settings*` and `/api/v1/adb/*`).

### 4.1 Update `/volume1/docker/battery-oracle/.env`

```env
CF_ACCESS_ENABLED=true
CF_ACCESS_TEAM_DOMAIN=hatala.cloudflareaccess.com
CF_ACCESS_AUD=<your-application-audience-tag>
CF_ACCESS_ADMIN_EMAILS=<your-google-email@gmail.com>
CF_ACCESS_ALLOWED_EMAILS=<your-google-email@gmail.com>
CF_ACCESS_PUBLIC_HOSTS=batteryoracle.hatala.online
CF_ACCESS_BYPASS_LAN=true
CF_ACCESS_BYPASS_CIDRS=192.168.2.0/24
```

*(To allow a second user later: add their email to the Cloudflare Access Policy -> **Include -> Emails** and comma-separated to `CF_ACCESS_ALLOWED_EMAILS`. If using optional Google login, also add them to Google Auth Platform -> **Audience -> Test users**. Leave them out of `CF_ACCESS_ADMIN_EMAILS` for non-admin access.)*

### 4.2 Recreate the Container on Synology

```bash
cd /volume1/docker/battery-oracle && docker compose up -d
```

### 4.3 Security & End-to-End Verification Checklist

1. **Healthcheck stays open:**
   ```bash
   curl -i http://192.168.2.20:8088/api/v1/health
   # Expected: HTTP/1.1 200 OK {"status":"ok","version":"2.0.63"}
   ```
2. **Direct LAN bypass works:**
   Open `http://192.168.2.20:8088` from a LAN browser -> loads directly with a **`LAN`** badge in the header.
3. **Fail-closed spoof tests (critical):**
   ```bash
   # Simulates cloudflared arriving from NAS IP with Cloudflare header, no JWT
   curl -i -H "Cf-Ray: spoof-test" http://192.168.2.20:8088/api/v1/reports
   # Expected: HTTP/1.1 401 Unauthorized

   # Simulates request targeting the public hostname without JWT
   curl -i -H "Host: batteryoracle.hatala.online" http://192.168.2.20:8088/api/v1/reports
   # Expected: HTTP/1.1 401 Unauthorized
   ```
4. **Public internet gate (One-Time PIN / Google + Google Authenticator):**
   - Open `https://batteryoracle.hatala.online` in an incognito window.
   - Confirm you see **only** the login method(s) you selected in Step 3.4 (**One-time PIN** and/or **Google**).
   - Sign in with your allowed email (enter the emailed One-Time PIN or complete Google sign-in) -> scan the QR code into **Google Authenticator** (first login) -> enter the 6-digit code.
   - Confirm the BatteryOracle header shows your email address, **`Admin`** badge, and a working Sign Out button (`/cdn-cgi/access/logout`).
5. **Confirm other `hatala.online` services are unaffected:**
   Open one of your other subdomains on `hatala.online` in incognito -> confirm its login/auth behavior did not change.
6. **Unauthorized account check (optional):**
   Try logging in with an unlisted email -> blocked by Cloudflare Access ("You don't have permission") and, for Google OAuth in Testing mode, blocked by Google as well.
