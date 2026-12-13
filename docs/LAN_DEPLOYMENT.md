# MAMS LAN deployment

One dedicated host runs the stack. Office PCs use `https://<MAMS_HOST>/`. Caddy serves the compiled Vue application and proxies Django on the same origin. Gunicorn, PostgreSQL, Redis, the Celery worker and Beat have no published ports. Only HTTPS TCP 443 is published.

## 1. Prepare the host

Use Docker Engine with Compose v2 on an x86-64 Linux host, or Docker Desktop in Linux-container mode on Windows. Confirm TCP 443 is free. Have IT confirm the host address, LAN prefix, firewall scope, and DNS. Prefer a company DNS name with a DHCP reservation or an IT-managed DNS record. If DNS is unavailable, use the confirmed IPv4 address.

Create two separate host directories. Use a durable local disk or an already-mounted NAS for media, and a separate backup destination. Make both writable by the application container (UID 10001 on Linux, or the corresponding Docker Desktop share permissions). Place an empty `.mams-storage` file in the media directory and `.mams-backup-root` in the backup directory **on the mounted destinations**. Create the `lan-certs` directory at the repository root, even when using Caddy's private CA. Keep that directory and `.env.lan` private to the host operator.

The LAN stack has a separate Compose project and database volume. Startup checks for pending migrations and exits if any exist. It does not apply migrations automatically. Follow the fresh-install bootstrap below only for a newly provisioned, dedicated database. To carry over an existing installation, arrange an approved backup, restore into a separate target, and verify that the restored database and media match before any cutover. Do not point the LAN stack at a live development media directory or reuse its database volume.

## 2. Set the deployment configuration

From the repository root, copy `.env.lan.example` to `.env.lan`. Use this file with every LAN Compose command. Values exported in the calling shell can override the file, so clear conflicting overrides before deployment. [Compose variable precedence](https://docs.docker.com/compose/how-tos/environment-variables/envvars-precedence).

| Value | Set it to |
| --- | --- |
| `MAMS_HOST` | The single DNS hostname or IPv4 address clients type, with no scheme, slash or port. It drives the TLS site, allowed Host header and trusted CSRF origin. |
| `MAMS_BIND_ADDRESS` | `0.0.0.0` for a changing address, or the assigned LAN interface IP to restrict the published socket. Configure the firewall in either case. |
| `MAMS_LAN_CIDRS` | IT-approved source ranges, separated by spaces. The example uses `192.0.2.0/24`. Confirm the actual prefix. |
| `MAMS_TLS` / `MAMS_CERT_DIR` | `internal` for Caddy's private CA, or `/certs/server.crt /certs/server.key` for an IT-provided full chain and private key. Use an absolute host certificate directory or keep the sample relative path, which resolves from `infrastructure/`. |
| `MAMS_MEDIA_DIR` / `MAMS_BACKUP_DIR` | Absolute host paths. Use forward slashes for Windows paths. The directories must exist with their expected markers and permissions. |
| `DJANGO_SECRET_KEY`, `POSTGRES_PASSWORD`, `REDIS_PASSWORD` | Three independent strong random secrets. Hex or base64url keeps quoting simple. Keep the same values across routine restarts. |
| `POSTGRES_DB`, `POSTGRES_USER` | Dedicated LAN database and service login. Preserve these names after initialization. Changing values in Compose does not reconfigure an already initialized PostgreSQL volume. |
| `BACKUP_RETENTION_DAYS`, `TIME_ZONE` | Retention in days and the organization time zone. Defaults are 30 days and `Africa/Cairo`. |

## 3. Build, bootstrap and start

PowerShell commands from the repository root. Linux operators can use the same `docker compose` arguments directly.

```powershell
$lan = @('--env-file', '.env.lan', '-f', 'infrastructure/compose.lan.yaml')
docker compose @lan config --quiet
docker compose @lan build backend edge
docker compose @lan run --rm --no-deps edge caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
```

For a **new, empty LAN database only**, initialize the schema and first administrator once. Stop if the services are using a volume or data source you did not intend to provision.

```powershell
docker compose @lan up -d --wait database redis
docker compose @lan run --rm --no-deps backend python manage.py migrate --noinput
docker compose @lan run --rm --no-deps backend python manage.py createsuperuser
```

For regular operation:

```powershell
docker compose @lan up -d --wait
docker compose @lan ps
docker compose @lan logs --tail 60 edge backend worker beat
docker compose @lan stop
```

To resume after a stop, use `up -d --wait`. To deploy a reviewed update, back up first, rebuild the images, check for pending schema changes and handle any needed production migration as a separate approved operation, then run `up -d --wait`. Use `up -d` after environment changes so Compose recreates services with their new settings. Avoid `down -v` during operation. It can remove database data and the private CA.

Beat schedules calendar and data-protection jobs. Use the host scheduler to run the existing `docker compose … exec -T backend python manage.py cleanup_uploads` when appropriate. Check backup history after provisioning and rehearse a restore on a separate target before relying on it.

## 4. Connect office PCs and manage certificates

- IT should allow inbound TCP 443 from the approved office networks only. Keep other inbound ports closed and avoid router forwarding. Verify the effective firewall behavior for Docker-published ports, especially on Linux. The Caddy allowlist checks the TCP peer address independently, without accepting client-supplied forwarding headers as proof of origin. [Caddy request matchers](https://caddyserver.com/docs/caddyfile/matchers).
- Prefer a company-issued certificate trusted by the office PCs. The certificate must include `MAMS_HOST` in its Subject Alternative Name, as DNS or IP according to the type. Replace expired certificates on the host and recreate the edge container after renewal.
- For `MAMS_TLS=internal`, export **only the public root certificate** after the first edge startup with `docker compose @lan cp edge:/data/caddy/pki/authorities/local/root.crt ./mams-lan-root.crt`. Have IT verify and distribute it via the company trust store or browser policy. Preserve the Caddy data volume across restarts. The CA private key stays on the server. [Caddy TLS configuration](https://caddyserver.com/docs/caddyfile/directives/tls).
- From another company PC, open `https://<MAMS_HOST>/`. The plain HTTP port is not published. Use application accounts for authorization. The office IP allowlist does not grant an account.

## 5. Change the address later

If using a DNS name and only the server IP changes, update the DNS record or reservation with IT. Update `MAMS_BIND_ADDRESS` if it names the old interface IP. The URL and certificate identity can stay the same. If the public hostname or IP itself changes, update `MAMS_HOST` in `.env.lan`, update the DNS record as applicable, and confirm the firewall/source ranges. With company PKI, install a certificate covering the new address before bringing up the new endpoint. Caddy's private issuer issues a certificate for the new name or IP using the same persisted CA. `docker compose @lan config --quiet` and `docker compose @lan up -d --wait` apply the changes without a frontend rebuild. Existing cookies are scoped to the old hostname, so users should sign in at the new URL.

## 6. Troubleshooting

| Symptom | Check |
| --- | --- |
| Name does not resolve or connection times out | From a client, run `Resolve-DnsName <name>` and `Test-NetConnection <name-or-ip> -Port 443`. Confirm DNS, interface bind, port conflicts and firewall. |
| HTTPS 403 before the app loads | Confirm the client's source CIDR. Docker Desktop or intervening NAT can change the peer seen by Caddy. Prefer a source-preserving host setup. If NAT is mandatory, have IT verify the host-side source filter before allowing any translated peer address. |
| Certificate warning | Check certificate SAN, expiry, full chain, and client trust. Use the configured hostname instead of substituting an IP. |
| Login or upload fails | Use the exact HTTPS origin. Check Django health and browser cookie/CSRF behavior. Browser upload IDs require a secure context. |
| Backend unhealthy or edge will not start | Inspect `ps` and logs. Check migration state, PostgreSQL/Redis health, host mounts, sentinel files, and permissions. Do not initialize another database to clear a readiness error. |
| Upload stalls or video cannot seek | Inspect browser and worker logs. Check client link, NAS throughput, free space, FFmpeg-supported formats, and whether any extra network proxy buffers or limits requests. Caddy forwards API request bodies and Range headers to Django without a media file-server route. [Caddy reverse proxy behavior](https://caddyserver.com/docs/caddyfile/directives/reverse_proxy). |

## 7. LAN smoke checklist

Run on the deployment host and at least one **different** company PC after IT configures the network and trust. Use approved test records.

- [ ] Confirm DNS, trusted HTTPS, Dashboard deep links and refresh. Confirm ports 5173, 8000, 5432 and 6379 are not reachable from the client. Check an unapproved source is denied.
- [ ] Check `/api/health/ready/`, worker activity and one Beat instance. Sign in as Admin, Editor and Viewer. Verify session cookies and CSRF, and confirm Viewer cannot upload or manage settings.
- [ ] Upload a small image and a large video that exercises chunks. Confirm processing completes and verify checksum/download behavior. Interrupt and retry a chunked transfer. Test the required maximum with representative network and storage capacity.
- [ ] Seek within a browser-compatible video and confirm its API sends `206 Partial Content` with `Content-Range`. Verify anonymous access to archive media is denied.
- [ ] Perform upload → library → project → approved version → delivery, then run a backup and restore to a separate test target. Restart the stack and confirm the expected data and certificates are still present.

### Verification performed on the development workstation

- Compose rendered successfully with temporary secrets and paths. Inspected the rendered configuration for a single published TCP 443, internal database/Redis networking, migration-check-only startup, and consistent host values after changing the address. Loaded the Django deployment settings for a DNS name and IPv4 address and confirmed allowed hosts, CSRF origins and secure cookies.
- Built the production Vue assets into a temporary directory (170 modules). Caddy validated the checked-in configuration for DNS and IPv4. A disposable, loopback-only Caddy instance served the built Vue assets and proxied a synthetic upstream. The probe verified TLS using that instance's CA, SPA deep links, the HTTPS proxy header, upload `PATCH`/offset forwarding, a `206` Range response, blocked `/media/` and a `403` for a disallowed source range. Temporary containers and the test network were removed.
- The full Compose image build was attempted and stopped while large base layers were still downloading. Full-stack container startup with the final images and real Django upload/worker/backup tests remain to be run. No existing database or media was used for these checks. Connectivity, DNS, certificate trust and access rules from a second company PC remain unverified.
