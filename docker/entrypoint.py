"""Container entrypoint: turn the server_auth pair into OpenBB's setting, then exec the server.

OpenBB reads the MCP server credentials from OPENBB_MCP_SERVER_AUTH as a JSON pair
'["user","pass"]'. Kubernetes hands us the two values separately (secretKeyRef), so this builds the
JSON with proper escaping and removes the separate variables before exec. The server refuses to
start without credentials: there is no unauthenticated mode.

Provider credentials need nothing here: OpenBB reads FRED_API_KEY from the environment itself.

SEC_USER_AGENT (optional): when set, the value is checked here and the command runs through
sec_user_agent.py, which replaces openbb-sec's hard-coded placeholder User-Agent in-process before
the server starts (see that module). Unset, the server runs unchanged and sends the placeholder.
No value is ever printed.
"""

from __future__ import annotations

import json
import os
import sys

from sec_user_agent import ENV_VAR as SEC_VAR
from sec_user_agent import SecUserAgentError, validate

USER_VAR = "MARKET_MCP_AUTH_USER"
PASSWORD_VAR = "MARKET_MCP_AUTH_PASSWORD"
OPENBB_VAR = "OPENBB_MCP_SERVER_AUTH"


def _fail(message: str) -> None:
    print(f"entrypoint: {message}", file=sys.stderr, flush=True)
    sys.exit(64)


def _server_auth(env: dict[str, str]) -> None:
    user = env.pop(USER_VAR, "")
    password = env.pop(PASSWORD_VAR, "")
    if user or password:
        if not (user and password):
            _fail(f"set both {USER_VAR} and {PASSWORD_VAR}")
        if ":" in user:
            _fail(f"{USER_VAR} must not contain ':' (clients send base64(user:password))")
        env[OPENBB_VAR] = json.dumps([user, password])
        return
    raw = env.get(OPENBB_VAR, "")
    try:
        pair = json.loads(raw) if raw else None
    except ValueError:
        pair = None
    if not (
        isinstance(pair, list) and len(pair) == 2 and all(isinstance(p, str) and p for p in pair)
    ):
        _fail(f"server auth is required: set {USER_VAR} and {PASSWORD_VAR}")


def _writable_home(env: dict[str, str]) -> None:
    home = env.get("HOME", "")
    if not home:
        _fail("HOME is not set")
    try:
        os.makedirs(os.path.join(home, ".openbb_platform"), exist_ok=True)
        os.makedirs(os.path.join(home, "OpenBBUserData", "cache"), exist_ok=True)
    except OSError as exc:
        _fail(f"HOME ({home}) must be writable (mount an emptyDir): {exc.strerror}")


def _sec_user_agent(env: dict[str, str], argv: list[str]) -> list[str]:
    """Route the command through the SEC User-Agent launcher when SEC_USER_AGENT is set."""
    if SEC_VAR not in env:
        return argv
    try:
        validate(env[SEC_VAR])
    except SecUserAgentError as exc:
        _fail(f"refusing to start: {exc}")
    launcher = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sec_user_agent.py")
    return [sys.executable, launcher, *argv]


def main() -> None:
    if len(sys.argv) < 2:
        _fail("no command given")
    env = dict(os.environ)
    _server_auth(env)
    _writable_home(env)
    argv = _sec_user_agent(env, sys.argv[1:])
    os.execvpe(argv[0], argv, env)


if __name__ == "__main__":
    main()
