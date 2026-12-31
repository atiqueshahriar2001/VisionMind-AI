import getpass
import secrets
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values
from psycopg import sql


ROOT = Path(__file__).resolve().parent
p = ROOT.parent / ".env"

old = dotenv_values(p, interpolate=False) if p.exists() else {}


def ask(label, key, default):
    value = old.get(key) or default
    return input(f"{label} [{value}]: ").strip() or value


print("VisionMind AI — PostgreSQL setup (password is not displayed)")

host = ask("Host", "DB_HOST", "127.0.0.1")
port = ask("Port", "DB_PORT", "5432")
name = ask("Database name", "DB_NAME", "visionmind")
user = ask("Database role", "DB_USER", "postgres")

pw = (
    getpass.getpass(
        "PostgreSQL password (Enter keeps existing if configured): "
    )
    or old.get("DB_PASSWORD", "")
)

params = {
    "host": host,
    "port": port,
    "user": user,
    "password": pw,
    "connect_timeout": 5,
}

try:
    try:
        with psycopg.connect(dbname=name, **params) as c:
            c.execute("SELECT 1")

    except psycopg.OperationalError as initial:
        with psycopg.connect(
            dbname="postgres",
            autocommit=True,
            **params,
        ) as c:

            if c.execute(
                "SELECT 1 FROM pg_database WHERE datname=%s",
                [name],
            ).fetchone():
                raise initial

            print(
                "Database not found. Attempting creation "
                "using the supplied role."
            )

            c.execute(
                sql.SQL("CREATE DATABASE {}").format(
                    sql.Identifier(name)
                )
            )

        with psycopg.connect(dbname=name, **params) as c:
            c.execute("SELECT 1")

except (psycopg.Error, ValueError) as e:
    print(
        "PostgreSQL connection failed. Verify that its Windows "
        "service is running and that the credentials/database "
        "role are correct."
    )
    print(str(e))
    sys.exit(1)


values = {
    "DB_HOST": host,
    "DB_PORT": port,
    "DB_NAME": name,
    "DB_USER": user,
    "DB_PASSWORD": pw,
    "DJANGO_SECRET_KEY": (
        old.get("DJANGO_SECRET_KEY")
        or secrets.token_urlsafe(48)
    ),
    "VISIONMIND_CPU": old.get("VISIONMIND_CPU", "1"),
    "VISIONMIND_OFFLINE": old.get("VISIONMIND_OFFLINE", "0"),
}

preserve_keys = (
    "VISIONMIND_CHECKPOINT_DIR",
    "DJANGO_ALLOWED_HOSTS",
    "DJANGO_CSRF_TRUSTED_ORIGINS",
    "DJANGO_CORS_ALLOWED_ORIGINS",
    "DJANGO_COOKIE_DOMAIN",
    "DJANGO_COOKIE_SECURE",
    "VITE_API_BASE_URL",
)

for key in preserve_keys:
    if key in old:
        values[key] = old[key]


def env_value(value):
    value = str(value)

    # Keep values safe for dotenv parsing.
    if any(char in value for char in ('\n', '\r', '\0')):
        raise ValueError(
            "Environment values cannot contain newline or null characters."
        )

    return (
        value.replace("\\", "\\\\")
        .replace("#", "\\#")
    )


p.write_text(
    "\n".join(
        f"{key}={env_value(value)}"
        for key, value in values.items()
    ) + "\n",
    encoding="utf-8",
)

print(
    "Database connection verified. "
    "Configuration saved to .env (keep this file private)."
)
