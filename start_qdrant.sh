#!/usr/bin/env bash
set -e

# Optional QDRANT_API_KEY und QDRANT_IMAGE_TAG aus .env laden
if [ -f .env ]; then
    QDRANT_API_KEY=$(grep -E '^QDRANT_API_KEY=' .env | tail -n 1 | cut -d= -f2- | tr -d '"' | tr -d "'" || true)
    QDRANT_IMAGE_TAG=$(grep -E '^QDRANT_IMAGE_TAG=' .env | tail -n 1 | cut -d= -f2- | tr -d '"' | tr -d "'" || true)
    export QDRANT_API_KEY
    export QDRANT_IMAGE_TAG
fi
QDRANT_IMAGE_TAG="${QDRANT_IMAGE_TAG:-v1.13.4}"

# Erstelle Storage-Verzeichnis falls nicht vorhanden
mkdir -p ./qdrant_storage

if docker compose version >/dev/null 2>&1; then
    echo "Starte Qdrant via Docker Compose..."
    docker compose up -d
elif which docker-compose >/dev/null 2>&1; then
    echo "Starte Qdrant via docker-compose..."
    docker-compose up -d
else
    echo "Starte Qdrant via Docker..."
    if docker ps -a --format '{{.Names}}' | grep -Eq "^archive_qdrant\$"; then
        docker start archive_qdrant
    else
        docker run -d \
            --name archive_qdrant \
            --restart unless-stopped \
            -p 127.0.0.1:6333:6333 \
            -p 127.0.0.1:6334:6334 \
            --memory=16g \
            --memory-swap=24g \
            -v "$(pwd)/qdrant_storage:/qdrant/storage" \
            -e QDRANT__SERVICE__ENABLE_STATIC_CONTENT=1 \
            -e QDRANT__SERVICE__API_KEY="${QDRANT_API_KEY:-}" \
            "qdrant/qdrant:${QDRANT_IMAGE_TAG}"
    fi
fi

echo "Qdrant läuft lokal auf 127.0.0.1. Dashboard: http://127.0.0.1:6333/dashboard"
