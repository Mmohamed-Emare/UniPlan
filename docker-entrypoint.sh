#!/bin/sh
set -eu

: "${SECRET_KEY:?SECRET_KEY must be provided through the environment}"

DATABASE_PATH="${DATABASE_PATH:-/data/uniplan.db}"
export DATABASE_PATH

database_directory="$(dirname "$DATABASE_PATH")"
mkdir -p "$database_directory"

if [ ! -f "$DATABASE_PATH" ]; then
    if [ ! -f /opt/uniplan-sample.db ]; then
        echo "Bundled sample database is missing." >&2
        exit 1
    fi

    echo "Initializing database from the synthetic sample dataset..."
    cp /opt/uniplan-sample.db "$DATABASE_PATH"
    chmod 600 "$DATABASE_PATH"
fi

python /app/migrations/apply_h08_preferences_notifications.py \
    --database "$DATABASE_PATH"

exec "$@"
