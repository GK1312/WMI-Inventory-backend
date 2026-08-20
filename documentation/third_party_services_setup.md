# Third-Party Services Setup (Native - No Docker)

Full step-by-step setup for the three external services the backend
depends on: **PostgreSQL** (primary **and** a real streaming read
replica), **Redis** (via Memurai, the Windows-native protocol-compatible
service), and **HashiCorp Vault** - installed directly on Windows, no
Docker. Every download link, exact version, installer field, and service
name to use is spelled out below.

For running the API itself against these, see
[`project_run.md`](project_run.md); for what each service is *for*
architecturally, see `../postgress.txt`, `../redis.txt`, and
`app/core/vault.py`.

> Docker-based versions of this setup (`docker/docker-compose.yml`,
> `docker/docker-compose.services.yml`) still exist in the repo if you
> ever want them again, but this guide - and the app's `.env.*` files -
> now target native installs as the primary path.

| Service | Purpose | Port | Version used in this guide | Download |
|---|---|---|---|---|
| PostgreSQL (primary) | System of record - users, targets, credentials, jobs, all scan results (`postgress.txt`) | 5432 | **18.6** | `winget` or enterprisedb.com |
| PostgreSQL (read replica) | Streaming physical replica of the primary - all reads that tolerate a few ms of lag go here (`postgress.txt` SS10) | 5433 | same binaries as primary | no separate download - reuses the primary's install |
| Memurai Developer (Redis-compatible) | Queues, fingerprint cache, locks, live progress pub/sub (`redis.txt`) | 6379 | product **4.1.2**, implements the Redis **8.2** protocol | memurai.com |
| HashiCorp Vault | Stores real credential secrets; Postgres only ever holds a `vault_ref` (`app/core/vault.py`) | 8200 | **2.0.4** | releases.hashicorp.com |

Pick **Option A** if everything runs on one machine. Pick **Option B** if
you want these services running on a second, always-on laptop instead -
this guide uses `192.168.1.102` throughout as that laptop's LAN IP.

**Why a real read replica, not just pointing `DATABASE_REPLICA_URL` at the
primary:** `app/core/database.py` routes all writes (and read-after-write)
through `get_db()` to the primary, and every other read through
`get_read_db()` to `DATABASE_REPLICA_URL`. Without a real replica that
routing is untested - a real streaming replica here means local dev
actually exercises the same primary/replica split (and replication-lag
behavior) the production design in `postgress.txt` depends on.

**Why not real Redis on Windows:** Redis Inc. doesn't ship an official
Windows build. The standard native alternative is **Memurai** - a
Windows-native service speaking the same protocol, so nothing in
`app/core/redis_client.py` needs to change.

---

## Prerequisites

- Windows 10/11 with `winget` (built into modern Windows - check with
  `winget --version`; if missing, install "App Installer" from the
  Microsoft Store).
- An **administrator PowerShell** window for every step below (installers,
  service registration, and firewall rules all need it).

---

## Option A: Single machine (local dev)

### 1. PostgreSQL 18.6 - primary

**Download:**
- Fastest: `winget install --id PostgreSQL.PostgreSQL.18 -e` (installs
  18.6, the current latest 18.x, matching `postgress.txt` schema
  compatibility on any 16+ release).
- Or manually: https://www.enterprisedb.com/downloads/postgres-postgresql-downloads
  - Under "Windows x86-64", pick version **18.6** and download it (a file
    named something like `postgresql-18.6-1-windows-x64.exe`).

**Install** - if you used `winget`, the graphical installer launches
automatically; if you downloaded manually, double-click the `.exe`. Work
through the wizard entering exactly these values:

| Screen | Field | Value to enter |
|---|---|---|
| Installation Directory | path | `C:\Program Files\PostgreSQL\18` (default - leave it) |
| Select Components | checkboxes | Leave all checked (PostgreSQL Server, pgAdmin 4, Stack Builder, Command Line Tools) |
| Data Directory | path | `C:\Program Files\PostgreSQL\18\data` (default - leave it) |
| Password | superuser password | **choose a strong password - write it down, you need it below** |
| Port | port number | `5432` (default - leave it) |
| Advanced Options | Locale | Default locale (leave it) |
| Pre Installation Summary | - | click **Next** |
| Ready to Install | - | click **Next** |
| Completing the Setup Wizard | "Launch Stack Builder" checkbox | **uncheck it** - not needed here |

This registers and starts a Windows service named
**`postgresql-x64-18`** automatically.

**Create the app's database and role** - open **"SQL Shell (psql)"** from
the Start Menu, press Enter through the `Server`/`Database`/`Port`/
`Username` prompts (defaults are fine) until it asks for the `postgres`
password you set above, then run:
```sql
CREATE USER wmi WITH PASSWORD 'choose-a-strong-password';
CREATE DATABASE wmi OWNER wmi;
```

Verify:
```powershell
psql -U wmi -d wmi -h localhost -p 5432 -c "SELECT version();"
```

### 2. PostgreSQL - read replica (same machine, port 5433)

No separate download - this reuses the `bin` folder from the install
above. All commands run in an **admin PowerShell**.

**a. Create a replication role on the primary** (open "SQL Shell (psql)"
again, connect as `postgres` like before):
```sql
CREATE ROLE replicator WITH REPLICATION LOGIN PASSWORD 'choose-a-strong-password';
```

**b. Configure the primary to accept replication connections:**
```powershell
notepad "C:\Program Files\PostgreSQL\18\data\postgresql.conf"
```
Set (search for each - they may already be present but commented out):
```conf
wal_level = replica
max_wal_senders = 10
max_replication_slots = 10
```
```powershell
notepad "C:\Program Files\PostgreSQL\18\data\pg_hba.conf"
```
Add this line at the end:
```
host    replication    replicator    127.0.0.1/32    scram-sha-256
```
Restart the primary to apply:
```powershell
Restart-Service postgresql-x64-18
```

**c. Clone the primary into a new data directory for the replica:**
```powershell
New-Item -ItemType Directory -Path "C:\PGReplica\18" -Force
& "C:\Program Files\PostgreSQL\18\bin\pg_basebackup.exe" `
  -h localhost -p 5432 -U replicator `
  -D "C:\PGReplica\18\data" `
  -Fp -Xs -P -R -C -S wmi_replica_slot
```
(enter the `replicator` password when prompted). Flags used: `-Fp` plain
format, `-Xs` stream WAL during the copy, `-P` show progress, `-R` write
`standby.signal` + `primary_conninfo` automatically (this is what makes it
start up *as a replica*), `-C -S wmi_replica_slot` create and use a named
replication slot so the primary retains WAL the replica still needs.

**d. Change the replica's port** (it copied the primary's config,
including `port = 5432`, which would collide). Don't edit `postgresql.conf`
by hand for this - `postgresql.auto.conf` (which `pg_basebackup -R` also
writes to, for `primary_conninfo`) always overrides `postgresql.conf`
regardless of what's in it, so setting the port there is both simpler and
guaranteed to actually take effect:
```powershell
Add-Content "C:\PGReplica\18\data\postgresql.auto.conf" "`nport = 5433"
```
(If you do edit `postgresql.conf` instead, double check there isn't a
second, later `port =` line still active - Postgres uses the *last*
matching line in the file, and a stray leftover `port = 5432` further down
will silently win.)

**e. Register and start it as its own Windows service:**

Registering without `-U` defaults the service to the **LocalSystem**
account - and PostgreSQL on Windows *refuses to start* under LocalSystem
or any administrator-equivalent account (a deliberate security check, not
a bug). Register it under the built-in **NetworkService** account instead
- low-privilege, no password required - and grant it access to the data
directory first (it was created under your own admin account, so
NetworkService can't read it yet):
```powershell
icacls "C:\PGReplica" /grant "NT AUTHORITY\NETWORK SERVICE:(OI)(CI)F" /T

& "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" register `
  -N postgresql-x64-18-replica `
  -D "C:\PGReplica\18\data" `
  -U "NT AUTHORITY\NetworkService" `
  -w
Start-Service postgresql-x64-18-replica
```
If you already registered it without `-U` (defaulting to LocalSystem) and
`Start-Service` failed: `Stop-Service postgresql-x64-18-replica
-ErrorAction SilentlyContinue`, then `pg_ctl unregister -N
postgresql-x64-18-replica`, then re-run the three commands above.

**Verify replication is actually working:**
```powershell
# on the primary - should show one row for the replica, state = streaming
psql -U postgres -h localhost -p 5432 -c "SELECT client_addr, state, sync_state FROM pg_stat_replication;"

# on the replica - should return t (true)
psql -U postgres -h localhost -p 5433 -c "SELECT pg_is_in_recovery();"

# the wmi database/role exist here too - replicated automatically, don't recreate them
psql -U wmi -d wmi -h localhost -p 5433 -c "SELECT count(*) FROM pg_stat_user_tables;"
```
Don't run any `CREATE`/`INSERT` against port `5433` - it's read-only by
design (a physical replica rejects writes).

### 3. Memurai Developer (Redis-compatible) - product 4.1.2

**Download:**
- Fastest: `winget install --id Memurai.MemuraiDeveloper -e`
- Or manually: https://www.memurai.com/get-memurai → **Developer Edition**
  → Download button (no separate account signup needed for Developer).

**Install** - the installer is a straightforward next-next-finish wizard;
defaults are fine (install path `C:\Program Files\Memurai`, no fields to
fill in). This registers and starts a Windows service named
**`Memurai`** automatically, listening on `127.0.0.1:6379` with no
password.

**Configure it** to match the hardening `redis.txt` requires:
```powershell
notepad "C:\Program Files\Memurai\memurai.conf"
```
Set:
```conf
requirepass choose-a-strong-password
maxmemory-policy noeviction
appendonly yes
```
Restart to apply:
```powershell
Restart-Service Memurai
```

Verify (the installer bundles `memurai-cli`):
```powershell
memurai-cli -a choose-a-strong-password ping
# expect: PONG
```

**Known limitation of the free Developer edition:** it self-limits to 10
days of continuous uptime before it stops and needs a manual restart
(`Restart-Service Memurai`), and it's licensed for dev/test only, not
production - that's expected, not a bug.

### 4. HashiCorp Vault - 2.0.4

**Download:**
- Fastest: `winget install --id Hashicorp.Vault -e`
- Or manually, direct binary:
  https://releases.hashicorp.com/vault/2.0.4/vault_2.0.4_windows_amd64.zip
  - Unzip it, and put the folder containing `vault.exe` on your PATH (or
    just `cd` into it each time you run a command below).

Either way this puts `vault.exe` on your PATH but does **not** register a
service - Vault dev mode is meant to be started per-session, matching how
this project already treats it everywhere else (ephemeral, in-memory,
resets on restart). Open a terminal you'll leave running, and start it:
```powershell
vault server -dev -dev-listen-address="127.0.0.1:8200" -dev-root-token-id="choose-a-dev-token"
```
Leave that window open - closing it stops Vault. In a **different**
terminal, verify:
```powershell
curl http://127.0.0.1:8200/v1/sys/health?standbyok=true
# expect: JSON with "initialized": true, "sealed": false
```

### 5. Point the app at them

Edit (or create from the example) `.env.development` in `backend/`:
```ini
DATABASE_URL=postgresql+asyncpg://wmi:choose-a-strong-password@localhost:5432/wmi
DATABASE_REPLICA_URL=postgresql+asyncpg://wmi:choose-a-strong-password@localhost:5433/wmi
REDIS_URL=redis://:choose-a-strong-password@localhost:6379/0
VAULT_ADDR=http://localhost:8200
VAULT_TOKEN=choose-a-dev-token
```
Note port **5433** for `DATABASE_REPLICA_URL` - that's the replica, not
the primary. Then run the app per `project_run.md`
(`poetry run uvicorn app.main:app --reload`).

### Managing the services

PostgreSQL (both instances) and Memurai start automatically on boot;
Vault does not (dev mode, must be started manually each time):
```powershell
Get-Service postgresql-x64-18, postgresql-x64-18-replica, Memurai
Restart-Service postgresql-x64-18, postgresql-x64-18-replica, Memurai
```
If you restart the **primary**, the replica keeps streaming once the
primary's back (it reconnects automatically). If you restart the
**replica**, it just resumes from where it left off.

---

## Option B: Two machines (services on 192.168.1.102)

Run the same installs above **on the services laptop**
(`192.168.1.102`) - primary Postgres, the replica (also on that same
laptop, port 5433 - see the note at the end of this section if you'd
rather put the replica on a third machine), Memurai, and Vault - then
make each one reachable from the LAN and open the firewall.

### On the services laptop (192.168.1.102)

**1. PostgreSQL primary and replica** - install and set up exactly as in
Option A steps 1-2, then additionally allow LAN connections:
```powershell
notepad "C:\Program Files\PostgreSQL\18\data\postgresql.conf"
```
Set:
```conf
listen_addresses = '*'
```
```powershell
notepad "C:\Program Files\PostgreSQL\18\data\pg_hba.conf"
```
Add a line (adjust the subnet if yours differs from `192.168.1.0/24`) -
this is *in addition to* the `replication` line from Option A step 2b:
```
host    wmi    wmi    192.168.1.0/24    scram-sha-256
```
Restart:
```powershell
Restart-Service postgresql-x64-18
```
The replica (`postgresql-x64-18-replica`) inherited `listen_addresses`
and `pg_hba.conf` from the primary when `pg_basebackup` copied it, so it's
already LAN-reachable too once restarted:
```powershell
Restart-Service postgresql-x64-18-replica
```

**2. Memurai** - allow LAN connections:
```powershell
notepad "C:\Program Files\Memurai\memurai.conf"
```
Set (in addition to `requirepass`/`maxmemory-policy`/`appendonly` from
Option A):
```conf
bind 0.0.0.0
```
```powershell
Restart-Service Memurai
```

**3. Vault** - listen on the LAN interface, not just localhost:
```powershell
vault server -dev -dev-listen-address="0.0.0.0:8200" -dev-root-token-id="choose-a-dev-token"
```

**4. Open the firewall**, scoped to your LAN subnet:
```powershell
New-NetFirewallRule -DisplayName "WMI services (Postgres primary+replica/Redis/Vault)" `
  -Direction Inbound -Action Allow -Protocol TCP `
  -LocalPort 5432,5433,6379,8200 -RemoteAddress 192.168.1.0/24
```

**5. Confirm the LAN IP is actually `192.168.1.102`:**
```powershell
ipconfig
```

> **If you'd rather run the replica on a third machine** instead of
> colocating it with the primary: install PostgreSQL there the same way
> (Option A step 1, but you only need the binaries - you can uncheck
> "Stack Builder" and even skip creating the `wmi` role/database, since
> `pg_basebackup` brings those over from the primary), point
> `pg_basebackup -h 192.168.1.102 -p 5432 ...` at the primary's LAN IP
> instead of `localhost`, and open port 5432 on the primary's firewall
> rule (already done above) to that third machine's IP.

### On this laptop - verify connectivity, then verify each service

**1. Raw reachability first:**
```powershell
Test-NetConnection 192.168.1.102 -Port 5432
Test-NetConnection 192.168.1.102 -Port 5433
Test-NetConnection 192.168.1.102 -Port 6379
Test-NetConnection 192.168.1.102 -Port 8200
# TcpTestSucceeded should be True for all four
```
If any fail, it's the firewall rule or `listen_addresses`/`bind` config on
the services laptop - fix that before looking at the app.

**2. PostgreSQL (primary and replica):**
```powershell
psql -U wmi -d wmi -h 192.168.1.102 -p 5432 -c "SELECT version();"
psql -U wmi -d wmi -h 192.168.1.102 -p 5433 -c "SELECT pg_is_in_recovery();"
```

**3. Memurai (Redis protocol):**
```powershell
memurai-cli -h 192.168.1.102 -a choose-a-strong-password ping
```

**4. Vault:**
```powershell
curl http://192.168.1.102:8200/v1/sys/health?standbyok=true
```

### Wire the app to point at it

```bash
cp .env.uat.example .env.uat
```
Edit `.env.uat` (gitignored, safe for real values):
```ini
DATABASE_URL=postgresql+asyncpg://wmi:<POSTGRES_PASSWORD>@192.168.1.102:5432/wmi
DATABASE_REPLICA_URL=postgresql+asyncpg://wmi:<POSTGRES_PASSWORD>@192.168.1.102:5433/wmi
REDIS_URL=redis://:<REDIS_PASSWORD>@192.168.1.102:6379/0
VAULT_ADDR=http://192.168.1.102:8200
VAULT_TOKEN=<VAULT_DEV_TOKEN>
```
Then:
```powershell
$env:ENVIRONMENT = "uat"
poetry run uvicorn app.main:app --reload
```
Check `http://localhost:8000/api/v1/health/ready` - all four dependencies
should report reachable.

---

## Uninstalling

```powershell
& "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" unregister -N postgresql-x64-18-replica
Remove-Item -Recurse -Force "C:\PGReplica"
winget uninstall PostgreSQL.PostgreSQL.18
winget uninstall Memurai.MemuraiDeveloper
winget uninstall Hashicorp.Vault
```
(PostgreSQL's uninstaller asks separately whether to delete the data
directory - decline if you want to keep the data. Unregister the replica
service *before* uninstalling the primary, since it removes the `bin`
folder the replica's service depends on.)

## Troubleshooting

- **Replica service registers fine but `Start-Service` fails with
  "Failed to start service"**: that message alone doesn't say why - two
  real causes, in the order to check them:
  1. **Wrong service account.** Registering without `-U` defaults to
     LocalSystem, which PostgreSQL refuses to run under (administrator-
     equivalent accounts are rejected on purpose). Fix: re-register under
     `NetworkService` per step 2e.
  2. **Port conflict**, once the account is right. The primary's
     `postgresql.conf` gets copied verbatim into the replica's data
     directory by `pg_basebackup`, including `port = 5432` - if step 2d's
     port change didn't actually take (or `postgresql.conf` has a second,
     later `port =` line overriding it), the replica tries to bind 5432
     and collides with the already-running primary.

  Either way, **don't trust `-l somefile.log` for the real error** - if
  `logging_collector = on` (the primary's default, which the replica
  inherits), Postgres immediately hands logging off to its own log
  directory and `-l`'s file only ever captures one line saying so. Get the
  actual error from there instead:
  ```powershell
  Get-ChildItem "C:\PGReplica\18\data\log" | Sort-Object LastWriteTime -Descending | Select-Object -First 3
  Get-Content "C:\PGReplica\18\data\log\<the newest non-empty one>.log"
  ```
  Look for `FATAL: could not create any TCP/IP sockets` / `could not bind
  ... Is another postmaster already running on port 5432?` - that's cause
  #2, fixed by setting the port in `postgresql.auto.conf` instead of
  `postgresql.conf` (step 2d) - `postgresql.auto.conf` always wins
  regardless of what `postgresql.conf` says.
- **`pg_ctl start` says `lock file "postmaster.pid" already exists` /
  "another postmaster (PID ...) running"**: this isn't necessarily a new
  failure - it means an instance is *already running* (often left over
  from an earlier manual `pg_ctl start` while debugging one of the above).
  Check first before assuming it's broken:
  ```powershell
  psql -U postgres -h localhost -p 5433 -c "SELECT pg_is_in_recovery();"
  ```
  If that returns `t`, the replica is fine - just running as a bare
  foreground process instead of through the Windows service. Stop it
  cleanly and let the service own it instead:
  ```powershell
  & "C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe" stop -D "C:\PGReplica\18\data"
  Start-Service postgresql-x64-18-replica
  ```
- **`Test-NetConnection` fails**: firewall rule missing/wrong subnet on
  the services laptop, or `listen_addresses`/`bind` still restricted to
  `127.0.0.1` - not an app problem, fix networking first.
- **Postgres/Memurai auth fails**: the password in `.env.development` or
  `.env.uat` doesn't match what you actually set - they're independent,
  nothing auto-syncs them.
- **`pg_basebackup` fails with "directory exists and is not empty"**:
  delete `C:\PGReplica\18\data` and re-run - it must be empty or absent.
- **`pg_stat_replication` shows no rows on the primary**: the replica
  service isn't running, or its `postgresql.auto.conf`/`standby.signal`
  didn't get written - re-run `pg_basebackup` with `-R` (step 2c);
  without it the replica won't know how to reach the primary.
- **Replica returns `pg_is_in_recovery() = f` (false)**: it's not actually
  a replica - `standby.signal` is missing from its data directory (again,
  a sign `-R` was dropped from the `pg_basebackup` command).
- **Memurai stopped responding after ~10 days**: expected - free
  Developer edition self-limits uptime. `Restart-Service Memurai`.
- **Vault unreachable after a reboot**: dev mode isn't a service - it
  stopped when its terminal window closed. Start it again (Option A step
  4 / Option B step 3); its token and any secrets are gone since dev mode
  is in-memory, matching the same trade-off the Docker version had.
- **Service laptop's IP changed**: `192.168.1.102` came from DHCP -
  re-run `ipconfig` there and update `.env.uat` if it drifted.

## Reminder

Vault here still runs in **dev mode** - in-memory, a fixed token you chose
at startup, no TLS. Fine for personal dev / this two-laptop UAT stand-in,
not equivalent to a real UAT/production Vault (that needs proper
initialization/unsealing, AppRole auth, and TLS - see `app/core/vault.py`'s
docstring and `../deployement.txt`).
