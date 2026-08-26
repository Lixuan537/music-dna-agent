# Connected Cloud Gateway deployment

This is the minimal production layout for the invitation-only Beta:

```text
Desktop -> HTTPS domain -> Caddy -> one FastAPI/Uvicorn process -> SQLite volume
                                                   -> Aliyun Bailian
```

The single Uvicorn worker is intentional because quota reservation and job persistence use one
SQLite database. Caddy is the only public service and obtains a trusted TLS certificate after the
domain points to the server and ports 80/443 are reachable.

## Server preparation

1. Provision one small Linux x64 server with Docker Compose and a persistent disk.
2. Point the chosen domain's A/AAAA record to the server.
3. Copy `.env.example` to `.env` **on the server only** and replace every placeholder.
4. Restrict `.env` to the server administrator and never commit or print it.
5. Run `docker compose up -d --build` from this directory.
6. Verify `https://YOUR_DOMAIN/healthz` returns `{"status":"ok"}`.

Only Caddy ports 80/443 should be public. Port 8000 is internal to the Compose network. Keep the
`gateway_data` and Caddy volumes across upgrades. Back up the Gateway SQLite volume before replacing
the server.

## Desktop release configuration

The public HTTPS URL is not a secret. Before building installers, generate the bundled config:

```bash
python packaging/write_release_config.py \
  --gateway-url "https://YOUR_DOMAIN" \
  --output build/release-config.json
```

The GitHub build uses the non-secret repository variable `MUSIC_DNA_PRODUCTION_GATEWAY_URL`.
`MUSIC_DNA_GATEWAY_URL` remains a runtime development override and takes priority.

Do not deploy until the real domain, TLS certificate, server-side secrets, backup policy and the
end-to-end invitation/quota/audio/text/recovery checklist have been verified.
