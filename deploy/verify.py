"""Smoke-test the production image with generated secrets and an ephemeral project."""

import os
import secrets
import subprocess
from pathlib import Path

os.chdir(Path(__file__).resolve().parents[1])
project = "sgcloudtest" + secrets.token_hex(6)
env = dict(os.environ)
for key in ("OWNER", "APP", "READER", "COOKIE", "INITIAL"):
    env[key + "_SECRET"] = secrets.token_hex(24)
env["SETUP_SECRET"] = env["OWNER_SECRET"]


def compose(*args, capture=False):
    return subprocess.run(
        ["docker", "compose", "-f", "deploy/verify.yaml", "-p", project, *args],
        env=env,
        check=True,
        text=True,
        capture_output=capture,
    ).stdout


def smoke():
    port = compose("port", "web", "10000", capture=True).strip().rsplit(":", 1)[1]
    subprocess.run(
        ["node", "../deploy/check.cjs", port],
        cwd="frontend",
        env={**os.environ, "TEST_PASSWORD": password},
        check=True,
    )


password = env["INITIAL_SECRET"]
try:
    compose("up", "-d", "--build", "--wait")
    smoke()
    env["SETUP_SECRET"] = env["INITIAL_SECRET"] = ""
    compose("up", "-d", "--no-build", "--wait")
    smoke()
    print("Hosted startup, private login and restart checks passed.")
except subprocess.CalledProcessError:
    compose("logs", "--tail", "25", "web")
    raise
finally:
    compose("down", "-v")
