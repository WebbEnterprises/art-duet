#!/usr/bin/env bash
# Starts ART · Duet on $PORT (8000 unless set). One web process; it starts each lesson as its own process.
set -eu
cd "$(dirname "$0")"
export PORT="${PORT:-8000}"
export ART_DATA_DIR="${ART_DATA_DIR:-./art-data}"
if [ -z "${ART_PASSWORD:-}" ]; then echo "Set ART_PASSWORD first: it is the password for the sign-in. See docs/DEPLOY.md." >&2; exit 1; fi
if [ -z "${ART_SECRET:-}" ]; then echo "Set ART_SECRET first: a long random value that signs the sign-in and locks saved keys. Make one with: python3 -c \"import secrets;print(secrets.token_hex(32))\"" >&2; exit 1; fi
mkdir -p "$ART_DATA_DIR"
exec python3 -m uvicorn art_server.web:app --host "${HOST:-0.0.0.0}" --port "$PORT" --proxy-headers --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}"
