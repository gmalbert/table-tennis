# Deployment — Cloudflare Pages + Oracle Cloud

Two-piece hosting for the Pong Odds app:

- **Cloudflare Pages** serves the built React SPA (static, free, global CDN).
- **An Oracle Cloud Always Free VM** runs the FastAPI API + `tt.db`.

A static-only deployment is not possible without dropping features: the
Predict and Model Lab pages run the Python forecast model against `tt.db`
for arbitrary user input (`POST /api/predict`, `/api/model-lab/*`), and the
Players / H2H / Tournaments / History pages issue live SQL against `tt.db`
(~1.4 GB — far beyond what Pages can host or ship to a browser). Everything
else already reads precomputed nightly artifacts.

```
GitHub Actions (nightly, existing)
  04:30 db-refresh → publishes tt.db release + commits data artifacts
  05:00 nightly-predictions → settles, precomputes, commits picks
  05:40 backtest → commits backtest report
  06:17 frontier-data odds sync → commits odds snapshots
        │
        ▼  (git pull + tt.db swap at 07:00 UTC, pong-refresh.timer)
Oracle VM: uvicorn (127.0.0.1:8000) ◄── Caddy (TLS) ◄── api.your-domain
        ▲
Cloudflare Pages: web/dist ◄── VITE_API_BASE=https://api.your-domain
```

## 1. Oracle VM (the API)

1. Create an [Oracle Cloud](https://www.oracle.com/cloud/free/) account
   (Always Free tier; a card is required for verification).
2. **Compute → Create VM**:
   - **Image:** Ubuntu 22.04 or 24.04 (Oracle Linux 8/9 also works — the
     setup script installs a supported Python).
   - **Shape:** `VM.Standard.A1.Flex` in your tenancy's home region. Start
     with 1 OCPU and 6 GB RAM if your Always Free allocation has room.
   - Add your SSH public key; note the public IP.
   - Networking: create a public subnet, then edit the **security list** to
     allow ingress TCP **22, 80, 443** (also check any NSG attached to the
     VNIC).
3. **DNS:** create an A record like `api.pong.example.com` → VM public IP.
   If the zone is on Cloudflare, set the record to **DNS only** (grey cloud)
   so Let's Encrypt can validate.
4. SSH into the VM and run:

   ```bash
   git clone https://github.com/gmalbert/table-tennis.git
   cd table-tennis
   sudo bash deploy/oracle-setup.sh api.pong.example.com https://your-pages-domain.pages.dev
   ```

   - Arg 1: the API domain from step 3 (Caddy provisions TLS for it).
   - Arg 2 (optional): the Pages origin to allow via CORS. Add it later if
     you don't know it yet — see §3.

   The script is idempotent: it installs packages, clones/updates the repo,
   creates the `pong` user + venv, installs the systemd units, sets up Caddy,
   and runs the first data refresh (downloads `tt.db`, ~1.4 GB).
5. Verify that `https://api.pong.example.com/healthz` returns `{"ok":true}`
   and `https://api.pong.example.com/api/health` returns `{"db_ready":true}`.

## 2. Cloudflare Pages (the SPA)

1. Cloudflare dashboard → **Workers & Pages → Create → Pages → Connect to
   Git** → select `gmalbert/table-tennis`, production branch `main`.
2. Build settings (auto-filled by the "Vite" preset):
   - **Root directory:** `web`
   - **Build command:** `npm run build`
   - **Build output directory:** `dist`
3. Environment variables for **Production**:
   - `VITE_API_BASE` = `https://api.pong.example.com`
   - Optional: `NODE_VERSION` = `22`
4. **Save and Deploy.** Every push to `main` rebuilds automatically.
   To connect a preview to the API, also set its API base and add its exact
   browser origin to `CORS_ORIGINS`.

## 3. Changing origins later

- **Pages domain changed / custom domain added:** update `VITE_API_BASE` in
  Pages settings, then **Deployments → ⋯ → Retry deploy** (it's baked in at
  build time). On the VM, edit `CORS_ORIGINS` in
  `/etc/systemd/system/pong-api.service` to the new origin (comma-separated
  list for several), then `sudo systemctl daemon-reload && sudo systemctl
  restart pong-api`.
- **API moved:** just change `VITE_API_BASE` and redeploy Pages.

## 4. Operations cheat-sheet

| Task | Command (on the VM) |
| --- | --- |
| API logs | `journalctl -u pong-api -f` |
| Refresh logs | `journalctl -u pong-refresh -n 50` |
| Manual data refresh | `sudo systemctl start pong-refresh.service` |
| Deploy code changes | `sudo systemctl start pong-refresh.service` |
| Timer schedule | `systemctl list-timers pong-refresh.timer` |

The VM refreshes after 07:00 UTC. The refresh service restarts the API after
a successful run so it loads any updated code and opens the current SQLite
snapshot. Streamlit and React read the same published data.

## Alternative deployment with Cloudflare Tunnel

On a VM with a host-level Cloudflare Tunnel, choose a free loopback port.
For example, check port 8010 with `sudo ss -ltnp 'sport = :8010'`.

```bash
sudo bash deploy/oracle-setup.sh api.pong.example.com https://your-pages-domain.pages.dev 8010 tunnel
```

Add the API hostname to the tunnel and route it to
`http://127.0.0.1:8010`. Tunnel mode skips Caddy and public firewall changes.
Set `VITE_API_BASE` in Pages to the HTTPS API hostname.
