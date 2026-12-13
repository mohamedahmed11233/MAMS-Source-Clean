"""Generate workstation-only secrets without overwriting an existing .env."""

import secrets
from pathlib import Path


def create_environment(root):
    target = root / ".env"
    if target.exists():
        raise FileExistsError(".env already exists; preserved without changes.")
    text = (root / ".env.example").read_text(encoding="utf-8")
    for key in ("DJANGO_SECRET_KEY", "POSTGRES_PASSWORD", "REDIS_PASSWORD"):
        text = text.replace(f"{key}=\n", f"{key}={secrets.token_urlsafe(48)}\n")
    with target.open("x", encoding="utf-8") as stream:
        stream.write(text)


if __name__ == "__main__":
    try:
        create_environment(Path(__file__).resolve().parent.parent)
    except FileExistsError as error:
        raise SystemExit(str(error)) from error
    print("Created .env with generated local secrets. Values were not printed.")
