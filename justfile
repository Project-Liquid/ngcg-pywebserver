# package-manager := "uv"

# Build dependencies and the frontend, then start the server
[default]
default:
    @just --justfile {{justfile()}} build
    @just --justfile {{justfile()}} run

# Sync Python dependencies and install/build the frontend
build:
    uv sync
    pnpm -C frontend install
    pnpm -C frontend build

# Serve the built app on 127.0.0.1:8000
run:
    uv run uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000

# Serve the built app on 0.0.0.0:8000 for LAN or Tailscale access
host:
    uv run uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000

# Run backend tests, backend lint, frontend lint, and frontend build
test:
    uv run pytest -q
    uv run ruff check .
    pnpm -C frontend lint
    pnpm -C frontend build

# Trust tailscale0 in firewalld and reload (firewalld only)
firewall-linux:
    sudo firewall-cmd --permanent --zone=trusted --add-interface=tailscale0
    sudo firewall-cmd --reload
