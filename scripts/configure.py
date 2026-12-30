"""Generate local, untracked settings once. Never overwrite an existing configuration."""
from pathlib import Path
import secrets

root = Path(__file__).resolve().parents[1]
with (root / ".env").open("x",encoding="utf8") as output:
    for line in (root / ".env.example").read_text(encoding="utf8").splitlines():
        key = line.partition("=")[0]
        if key.endswith("_PASSWORD") or key=="SESSION_SECRET":
            line = key + "=" + secrets.token_hex(24)
        print(line,file=output)
print("Saved .env. Local accounts use DEMO_PASSWORD. Keep this file private.")
