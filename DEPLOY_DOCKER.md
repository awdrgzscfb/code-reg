# Docker Deployment

## Scope

This project can run inside Docker on a Linux VPS for the Flask web panel and the Python task workers.

Current limitation:

- `SingBox` management in this repo is Windows-specific and expects `core/sing-box.exe`.
- On a Linux VPS container, set `proxy_mode` to `fixed` and keep `singbox_enabled` disabled.

## Quick Start

1. Prepare `config.json`.

Recommended Linux container settings:

- `proxy_mode`: `fixed`
- `singbox_enabled`: `false`
- `proxy`: set your external proxy URL if needed

2. Build and start:

```bash
docker compose up -d --build
```

3. Open:

```text
http://<your-vps-ip>:5001
```

## Persistent Data

The compose file mounts:

- `./config.json` -> `/app/config.json`
- `./data` -> `/app/data`
- `./logs` -> `/app/logs`

So account files, tokens, history, and logs stay on the VPS host.

## Update

```bash
docker compose down
docker compose up -d --build
```

## Logs

```bash
docker compose logs -f
```

## Important Notes

### 1. Playwright

This image does not preinstall Chromium browsers.

If your registration flow requires Playwright-based Sentinel solving, you need to extend the image and install Playwright browsers manually.

### 2. SingBox

Do not enable the built-in SingBox manager in this Linux container.

The current implementation references:

- `sing-box.exe`
- Windows process cleanup commands

It is not ready for Linux container runtime.

### 3. Public Exposure

If you expose this on a public VPS, put Nginx or Caddy in front of port `5001`, and restrict access by IP or basic auth.
