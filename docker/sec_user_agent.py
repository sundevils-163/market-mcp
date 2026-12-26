"""Send the operator's SEC User-Agent instead of OpenBB's hard-coded placeholder.

SEC EDGAR asks every client to identify itself with a User-Agent of the form
"<Organization> <contact email>". openbb-sec 2.0.0 has no setting for it: it hard-codes
placeholders in module-level header dicts and in one request built inside a fetcher. This module
replaces them in the server process, before the server starts, with the value of SEC_USER_AGENT
(mapped from a Kubernetes Secret). The root filesystem is read-only and the value is a secret, so
nothing is rewritten on disk.

Two layers, both applied by ``apply()``:

1. The shared header dicts are updated in place. Every openbb_sec module that does
   ``from openbb_sec.utils.definitions import SEC_HEADERS`` (or ``HEADERS``) holds the same dict
   object, so in-place assignment reaches all of them regardless of import order, including the
   urllib range reads that read ``SEC_HEADERS["User-Agent"]`` at call time.
2. ``openbb_core.provider.utils.helpers.amake_request`` and ``make_request``, the two functions
   every openbb_sec HTTP request goes through (aiohttp and requests), are wrapped: a request to
   sec.gov or a subdomain gets the configured User-Agent on a copy of its headers, whatever the
   caller passed. This covers the header literal in ``models/latest_financial_reports.py`` and any
   SEC request that passes no User-Agent. Other hosts (Cboe, FRED) are left alone.

A missing patch target (the package changed) is an error: with SEC_USER_AGENT set the server never
starts sending the placeholder silently. The value is never printed.

Run as a launcher by the entrypoint when SEC_USER_AGENT is set:

    python /app/sec_user_agent.py openbb-mcp --host 0.0.0.0 ...

It validates, patches, then runs the named console script in this same process.
"""

from __future__ import annotations

import functools
import importlib
import inspect
import re
import sys
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

ENV_VAR = "SEC_USER_AGENT"
MAX_LENGTH = 200
EXIT_INVALID = 64
EXIT_PATCH_FAILED = 70

# Module-level header dicts in openbb-sec 2.0.0 that carry a hard-coded User-Agent.
HEADER_DICTS: tuple[tuple[str, str], ...] = (
    ("openbb_sec.utils.definitions", "SEC_HEADERS"),
    ("openbb_sec.utils.definitions", "HEADERS"),
    ("openbb_sec.utils.form4", "SEC_HEADERS"),
)
# The request helpers every openbb_sec HTTP call goes through.
REQUEST_MODULE = "openbb_core.provider.utils.helpers"
REQUEST_FUNCTIONS: tuple[str, ...] = ("amake_request", "make_request")

SEC_DOMAIN = "sec.gov"
_MARKER = "__sec_user_agent_wrapped__"
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")
_PLACEHOLDER_EMAILS = (
    "definitelynot@fakecompany.com",
    "jesus@stainedglass.com",
    "support@openbb.co",
)


class SecUserAgentError(Exception):
    """The value is invalid or the patch target is missing. Messages never contain the value."""


def validate(value: str) -> str:
    """Return ``value`` if it is an acceptable SEC User-Agent, else raise SecUserAgentError."""
    if not value:
        raise SecUserAgentError(f"{ENV_VAR} is empty")
    if len(value) > MAX_LENGTH:
        raise SecUserAgentError(f"{ENV_VAR} is longer than {MAX_LENGTH} characters")
    if "\n" in value or "\r" in value:
        raise SecUserAgentError(f"{ENV_VAR} must be a single line")
    if any(not (" " <= ch <= "~") for ch in value):
        raise SecUserAgentError(f"{ENV_VAR} must be printable ASCII")
    if value != value.strip():
        raise SecUserAgentError(f"{ENV_VAR} must not start or end with whitespace")
    if " " not in value or not any(_EMAIL.fullmatch(part) for part in value.split()):
        raise SecUserAgentError(f"{ENV_VAR} must look like '<Organization> <contact email>'")
    lowered = value.lower()
    if any(placeholder in lowered for placeholder in _PLACEHOLDER_EMAILS):
        raise SecUserAgentError(f"{ENV_VAR} is one of OpenBB's placeholders")
    return value


def is_sec_url(url: Any) -> bool:
    """True when ``url`` points at sec.gov or a subdomain (www, efts, data, ...)."""
    try:
        host = (urlsplit(str(url)).hostname or "").rstrip(".").lower()
    except ValueError:
        return False
    return host == SEC_DOMAIN or host.endswith("." + SEC_DOMAIN)


def _with_user_agent(headers: Any, user_agent: str) -> dict[str, str]:
    """A new header dict with every User-Agent spelling replaced by ``user_agent``."""
    out = {k: v for k, v in dict(headers or {}).items() if str(k).lower() != "user-agent"}
    out["User-Agent"] = user_agent
    return out


def _wrap(func: Callable[..., Any], user_agent: str) -> Callable[..., Any]:
    """Wrap ``amake_request`` / ``make_request`` (both take ``url`` first)."""
    original = getattr(func, "__wrapped__", func) if getattr(func, _MARKER, False) else func

    def _fix(args: tuple[Any, ...], kwargs: dict[str, Any]) -> dict[str, Any]:
        url = args[0] if args else kwargs.get("url")
        if is_sec_url(url):
            kwargs = {**kwargs, "headers": _with_user_agent(kwargs.get("headers"), user_agent)}
        return kwargs

    if inspect.iscoroutinefunction(original):

        @functools.wraps(original)
        async def async_wrapper(*args: Any, **kwargs: Any) -> Any:
            return await original(*args, **_fix(args, kwargs))

        wrapper: Callable[..., Any] = async_wrapper
    else:

        @functools.wraps(original)
        def sync_wrapper(*args: Any, **kwargs: Any) -> Any:
            return original(*args, **_fix(args, kwargs))

        wrapper = sync_wrapper
    setattr(wrapper, _MARKER, True)
    return wrapper


def _import(name: str) -> Any:
    try:
        return importlib.import_module(name)
    except Exception as exc:  # noqa: BLE001 - any import failure means the target is gone
        raise SecUserAgentError(f"cannot import {name}: {type(exc).__name__}") from None


def apply(user_agent: str) -> None:
    """Install ``user_agent`` for every SEC request. Raises SecUserAgentError if a target is gone.

    The request helpers are wrapped first, before openbb_sec is imported, so no openbb_sec module
    can bind the unwrapped functions at import time.
    """
    validate(user_agent)
    helpers = _import(REQUEST_MODULE)
    wrapped: dict[str, Callable[..., Any]] = {}
    for name in REQUEST_FUNCTIONS:
        func = getattr(helpers, name, None)
        if not callable(func):
            raise SecUserAgentError(f"patch target missing: {REQUEST_MODULE}.{name}")
        wrapped[name] = _wrap(func, user_agent)

    targets: list[dict[str, str]] = []
    for module_name, attr in HEADER_DICTS:
        headers = getattr(_import(module_name), attr, None)
        if not isinstance(headers, dict) or "User-Agent" not in headers:
            raise SecUserAgentError(f"patch target missing: {module_name}.{attr}['User-Agent']")
        targets.append(headers)

    # Every target exists: now change them, so a failure above leaves nothing half-patched.
    for name, func in wrapped.items():
        setattr(helpers, name, func)
    for headers in targets:
        headers["User-Agent"] = user_agent


def _console_script(name: str) -> Callable[[], Any]:
    from importlib.metadata import entry_points

    base = name.rsplit("/", 1)[-1]
    found = list(entry_points(group="console_scripts", name=base))
    if not found:
        raise SecUserAgentError(f"{base} is not an installed Python console script")
    return found[0].load()


def _fail(message: str, code: int) -> None:
    print(f"sec-user-agent: {message}", file=sys.stderr, flush=True)
    sys.exit(code)


def main(argv: list[str] | None = None) -> None:
    """Validate SEC_USER_AGENT, patch, then run the console script ``argv[0]`` in-process."""
    import os

    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        _fail("no command given", EXIT_INVALID)
    try:
        user_agent = validate(os.environ.get(ENV_VAR, ""))
    except SecUserAgentError as exc:
        _fail(f"refusing to start: {exc}", EXIT_INVALID)
    try:
        apply(user_agent)
        script = _console_script(args[0])
    except SecUserAgentError as exc:
        _fail(
            f"refusing to start with {ENV_VAR} set: {exc} (did openbb-sec or openbb-core change?)",
            EXIT_PATCH_FAILED,
        )
    print("sec-user-agent: SEC User-Agent set", file=sys.stderr, flush=True)
    sys.argv = [args[0].rsplit("/", 1)[-1], *args[1:]]
    sys.exit(script())


if __name__ == "__main__":
    main()
