"""Run Go integration tests against the local Compose PostgreSQL, without printing credentials.

Start first: docker compose up -d postgres
Usage: python3 scripts/test-postgres.py [Go test arguments]
Default: go test -race ./...
Tests create and remove isolated schemas; application tables are not reset.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote


def main():
    root = Path(__file__).resolve().parent.parent
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    postgres = json.loads(result.stdout)["services"]["postgres"]
    env = postgres["environment"]
    port = next(p["published"] for p in postgres["ports"] if int(p["target"]) == 5432)
    url = (
        "postgres://"
        + quote(env["POSTGRES_USER"], safe="")
        + ":"
        + quote(env["POSTGRES_PASSWORD"], safe="")
        + "@127.0.0.1:"
        + str(port)
        + "/"
        + quote(env["POSTGRES_DB"], safe="")
        + "?sslmode=disable"
    )
    test_env = dict(os.environ, TEST_DATABASE_URL=url)
    if sys.argv[1:2] == ["--python"]:
        test_env["PYTHONPATH"] = str(root / "services/py-ai/src")
        return subprocess.run(
            [sys.executable, "-m", "pytest", *(sys.argv[2:] or ["-q"])],
            cwd=root / "services/py-ai",
            env=test_env,
            check=False,
        ).returncode
    args = sys.argv[1:] or ["-race", "./..."]
    return subprocess.run(
        ["go", "test", *args],
        cwd=root / "services/go-api",
        env=test_env,
        check=False,
    ).returncode


if __name__ == "__main__":
    raise SystemExit(main())
