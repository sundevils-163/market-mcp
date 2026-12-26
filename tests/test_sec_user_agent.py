"""Tests for docker/sec_user_agent.py: the SEC User-Agent replacement. No network.

Run against the pinned packages (see README.md, "Tests"):

    python -m unittest discover -s tests -v

HTTP requests go to a recording HTTP proxy on 127.0.0.1 (aiohttp, requests and urllib all honour
HTTP_PROXY), so the assertions are on the headers the real client stacks put on the wire. Fetchers
with hard-coded https URLs are driven through a recording session instead. HOME is a temporary
directory, so no OpenBB settings file of the person running the tests is read.
"""

from __future__ import annotations

import asyncio
import contextlib
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from typing import ClassVar
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
DOCKER = ROOT / "docker"
_HOME = tempfile.mkdtemp(prefix="market-mcp-test-home-")
os.environ["HOME"] = _HOME
for _var in ("http_proxy", "https_proxy", "no_proxy", "NO_PROXY", "ALL_PROXY", "all_proxy"):
    os.environ.pop(_var, None)
sys.path.insert(0, str(DOCKER))

import sec_user_agent as sua

UA = "Example Org admin@example.com"
PLACEHOLDER = "definitelynot@fakecompany.com"
OTHER_UA = "Example Client/1.0"


class _Recorder(http.server.BaseHTTPRequestHandler):
    """Acts as an HTTP proxy: records the absolute URL and headers, answers with a canned body."""

    seen: ClassVar[list[tuple[str, dict[str, str]]]] = []

    def do_GET(self) -> None:
        type(self).seen.append((self.path, dict(self.headers.items())))
        if self.path.endswith(".xml"):
            body, ctype = b"<ownershipDocument></ownershipDocument>", "application/xml"
        else:
            body, ctype = b"{}", "application/json"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args: object) -> None:
        pass


class _FakeResponse:
    status = 200
    headers: ClassVar[dict[str, str]] = {"Content-Type": "application/json"}

    async def json(self) -> dict:
        return {"hits": {"total": {"value": 0}, "hits": []}}

    async def text(self, *args: object, **kwargs: object) -> str:
        return "{}"

    async def read(self) -> bytes:
        return b"{}"


class _FakeSession:
    """Stands in for openbb-core's aiohttp session; records what each request was given."""

    calls: ClassVar[list[tuple[str, dict[str, str]]]] = []

    async def request(self, method: str, url: str, **kwargs: object) -> _FakeResponse:
        type(self).calls.append((url, dict(kwargs.get("headers") or {})))
        return _FakeResponse()

    async def close(self) -> None:
        pass


def _user_agent(headers: dict[str, str]) -> str | None:
    found = [v for k, v in headers.items() if k.lower() == "user-agent"]
    return found[-1] if found else None


def setUpModule() -> None:
    sua.apply(UA)


class ValidateTest(unittest.TestCase):
    def test_accepts_name_and_email(self) -> None:
        for value in (UA, "Example Org Research admin@example.com", "admin@example.com Example"):
            self.assertEqual(sua.validate(value), value)

    def test_refuses_invalid_values(self) -> None:
        bad = {
            "": "empty",
            "Example Org": "look like",
            "admin@example.com": "look like",
            "Example Org admin@example": "look like",
            "Example Org admin@example.com\n": "single line",
            "Example Org\nadmin@example.com": "single line",
            " Example Org admin@example.com": "whitespace",
            "Example Org\tadmin@example.com": "printable ASCII",
            "Exämple Org admin@example.com": "printable ASCII",
            "Example Org " + "a" * 200 + "@example.com": "longer than",
            "my real company name " + PLACEHOLDER: "placeholder",
        }
        for value, reason in bad.items():
            with self.subTest(reason=reason), self.assertRaises(sua.SecUserAgentError) as ctx:
                sua.validate(value)
            self.assertIn(reason, str(ctx.exception))
            if value:
                self.assertNotIn(value.strip(), str(ctx.exception))

    def test_sec_hosts(self) -> None:
        for url in ("https://www.sec.gov/x", "https://efts.sec.gov/LATEST", "http://sec.gov/"):
            self.assertTrue(sua.is_sec_url(url), url)
        for url in (
            "https://cdn.cboe.com/x",
            "https://notsec.gov/",
            "https://sec.gov.example.com/",
        ):
            self.assertFalse(sua.is_sec_url(url), url)


class HeaderDictTest(unittest.TestCase):
    def test_shared_dicts_replaced(self) -> None:
        from openbb_sec.utils import definitions, form4

        for headers in (definitions.SEC_HEADERS, definitions.HEADERS, form4.SEC_HEADERS):
            self.assertEqual(headers["User-Agent"], UA)

    def test_no_loaded_openbb_sec_dict_keeps_another_user_agent(self) -> None:
        import openbb_sec  # noqa: F401 - loads every model module

        for name, module in list(sys.modules.items()):
            if not name.startswith("openbb_sec") or module is None:
                continue
            for attr, value in vars(module).items():
                if isinstance(value, dict) and "User-Agent" in value:
                    with self.subTest(target=f"{name}.{attr}"):
                        self.assertEqual(value["User-Agent"], UA)

    def test_known_hard_coded_user_agents(self) -> None:
        """Tripwire: a package upgrade that adds a hard-coded User-Agent must be reviewed here."""
        import openbb_sec

        pkg = Path(openbb_sec.__file__).parent
        literal = re.compile(r"""["']User-Agent["']\s*:\s*["']""")
        found = sorted(
            str(path.relative_to(pkg))
            for path in pkg.rglob("*.py")
            if literal.search(path.read_text(encoding="utf-8"))
        )
        self.assertEqual(
            found,
            ["models/latest_financial_reports.py", "utils/definitions.py", "utils/form4.py"],
        )


class WireHeadersTest(unittest.TestCase):
    """The User-Agent the real HTTP stacks send, seen by a recording proxy."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Recorder)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        proxy = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.env = mock.patch.dict(os.environ, {"HTTP_PROXY": proxy, "HTTPS_PROXY": proxy})
        cls.env.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.env.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self) -> None:
        _Recorder.seen.clear()

    def _sent(self, url: str) -> dict[str, str]:
        matches = [headers for path, headers in _Recorder.seen if path == url]
        self.assertTrue(matches, f"no request reached the proxy for {url}")
        return matches[-1]

    def assert_sec_ua(self, url: str) -> None:
        headers = self._sent(url)
        self.assertEqual(_user_agent(headers), UA)
        self.assertNotIn(PLACEHOLDER, json.dumps(headers))

    def test_aiohttp_paths(self) -> None:
        from openbb_sec.utils.cache import cached_request
        from openbb_sec.utils.definitions import HEADERS, SEC_HEADERS
        from openbb_sec.utils.ratelimit import sec_amake_request

        async def run() -> None:
            await sec_amake_request("http://www.sec.gov/a.json", headers=SEC_HEADERS)
            await sec_amake_request("http://data.sec.gov/b.json", headers=HEADERS)
            await sec_amake_request("http://www.sec.gov/c.json")  # no headers at all
            await sec_amake_request("http://efts.sec.gov/d.json", headers={"user-agent": OTHER_UA})
            await cached_request("http://www.sec.gov/e.json", headers=HEADERS, use_cache=False)

        asyncio.run(run())
        for url in ("a", "b", "c", "d", "e"):
            host = {"b": "data", "d": "efts"}.get(url, "www")
            self.assert_sec_ua(f"http://{host}.sec.gov/{url}.json")

    def test_form4(self) -> None:
        from openbb_sec.utils.form4 import get_form_4_data

        asyncio.run(get_form_4_data("http://www.sec.gov/f4.xml"))
        self.assert_sec_ua("http://www.sec.gov/f4.xml")

    def test_requests_paths(self) -> None:
        from openbb_sec.utils.cache import cached_bytes, cached_text
        from openbb_sec.utils.definitions import HEADERS, SEC_HEADERS
        from openbb_sec.utils.ratelimit import sec_make_request

        sec_make_request("http://www.sec.gov/g.json", headers={**SEC_HEADERS, "Host": "x"})
        sec_make_request("http://www.sec.gov/h.json")
        cached_text("http://www.sec.gov/i.json", headers=HEADERS, use_cache=False)
        cached_bytes("http://www.sec.gov/j.json", headers=SEC_HEADERS, use_cache=False)
        for url in ("g", "h", "i", "j"):
            self.assert_sec_ua(f"http://www.sec.gov/{url}.json")

    def test_urllib_range_read(self) -> None:
        from openbb_sec.utils.definitions import SEC_HEADERS
        from openbb_sec.utils.helpers import _sec_range_read

        # helpers._fetch_13f_filers / _fetch_series_name_map read the UA from SEC_HEADERS.
        _sec_range_read("http://www.sec.gov/k.json", SEC_HEADERS["User-Agent"], "bytes=0-1")
        self.assert_sec_ua("http://www.sec.gov/k.json")

    def test_other_hosts_untouched(self) -> None:
        from openbb_core.provider.utils.helpers import amake_request, make_request

        asyncio.run(amake_request("http://cdn.cboe.com/l.json", headers={"User-Agent": OTHER_UA}))
        make_request("http://api.stlouisfed.org/m.json", headers={"User-Agent": OTHER_UA})
        self.assertEqual(_user_agent(self._sent("http://cdn.cboe.com/l.json")), OTHER_UA)
        self.assertEqual(_user_agent(self._sent("http://api.stlouisfed.org/m.json")), OTHER_UA)


class FetcherTest(unittest.TestCase):
    """Fetchers with hard-coded https URLs, driven through a recording session."""

    def setUp(self) -> None:
        _FakeSession.calls.clear()

        async def fake_session(**kwargs: object) -> _FakeSession:
            return _FakeSession()

        patcher = mock.patch(
            "openbb_core.provider.utils.helpers.get_async_requests_session", fake_session
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, coro: object) -> None:
        with contextlib.suppress(Exception):  # empty canned results may raise EmptyDataError
            asyncio.run(coro)  # type: ignore[arg-type]
        self.assertTrue(_FakeSession.calls, "the fetcher made no request")
        for url, headers in _FakeSession.calls:
            with self.subTest(url=url.split("?", 1)[0]):
                self.assertTrue(sua.is_sec_url(url))
                self.assertEqual(_user_agent(headers), UA)

    def test_latest_financial_reports_literal(self) -> None:
        from openbb_sec.models.latest_financial_reports import (
            SecLatestFinancialReportsFetcher,
            SecLatestFinancialReportsQueryParams,
        )

        query = SecLatestFinancialReportsQueryParams(date="2026-12-24")
        self._run(SecLatestFinancialReportsFetcher.aextract_data(query, None))

    def test_full_text_search(self) -> None:
        from openbb_sec.models.full_text_search import (
            SecFullTextSearchFetcher,
            SecFullTextSearchQueryParams,
        )

        query = SecFullTextSearchQueryParams(query="dividend")
        self._run(SecFullTextSearchFetcher.aextract_data(query, None))


class MissingTargetTest(unittest.TestCase):
    def test_header_dict_without_user_agent(self) -> None:
        from openbb_sec.utils import form4

        with (
            mock.patch.object(form4, "SEC_HEADERS", {"Accept-Encoding": "gzip"}),
            self.assertRaises(sua.SecUserAgentError) as ctx,
        ):
            sua.apply(UA)
        self.assertIn("openbb_sec.utils.form4.SEC_HEADERS", str(ctx.exception))

    def test_header_dict_gone(self) -> None:
        from openbb_sec.utils import definitions

        saved = definitions.HEADERS
        del definitions.HEADERS
        try:
            with self.assertRaises(sua.SecUserAgentError) as ctx:
                sua.apply(UA)
        finally:
            definitions.HEADERS = saved
        self.assertIn("openbb_sec.utils.definitions.HEADERS", str(ctx.exception))

    def test_module_gone(self) -> None:
        with (
            mock.patch.dict(sys.modules, {"openbb_sec.utils.form4": None}),
            self.assertRaises(sua.SecUserAgentError) as ctx,
        ):
            sua.apply(UA)
        self.assertIn("cannot import openbb_sec.utils.form4", str(ctx.exception))

    def test_request_helper_gone(self) -> None:
        from openbb_core.provider.utils import helpers

        with (
            mock.patch.object(helpers, "make_request", None),
            self.assertRaises(sua.SecUserAgentError) as ctx,
        ):
            sua.apply(UA)
        self.assertIn("make_request", str(ctx.exception))

    def test_launcher_exits_when_target_missing(self) -> None:
        error = sua.SecUserAgentError("patch target missing: x")
        with (
            open(os.devnull, "w") as devnull,
            mock.patch.dict(os.environ, {sua.ENV_VAR: UA}),
            mock.patch.object(sua, "apply", side_effect=error),
            contextlib.redirect_stderr(devnull),
            self.assertRaises(SystemExit) as ctx,
        ):
            sua.main(["openbb-mcp"])
        self.assertEqual(ctx.exception.code, sua.EXIT_PATCH_FAILED)

    def test_rewrap_is_idempotent(self) -> None:
        from openbb_core.provider.utils import helpers

        sua.apply(UA)
        inner = helpers.amake_request.__wrapped__
        self.assertFalse(getattr(inner, "__sec_user_agent_wrapped__", False))


class EntrypointTest(unittest.TestCase):
    """The real entrypoint and launcher, as processes."""

    def _run(self, sec_value: str | None, *command: str) -> subprocess.CompletedProcess[str]:
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": tempfile.mkdtemp(prefix="market-mcp-test-home-"),
            "MARKET_MCP_AUTH_USER": "test",
            "MARKET_MCP_AUTH_PASSWORD": "test-only-password",
        }
        if sec_value is not None:
            env[sua.ENV_VAR] = sec_value
        return subprocess.run(
            [sys.executable, str(DOCKER / "entrypoint.py"), *command],
            env=env,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )

    def test_refuses_invalid_value(self) -> None:
        value = "Example Org no-email-here"
        result = self._run(value, sys.executable, "-c", "pass")
        self.assertEqual(result.returncode, 64)
        self.assertIn("refusing to start", result.stderr)
        self.assertNotIn(value, result.stderr + result.stdout)

    def test_unset_runs_command_directly(self) -> None:
        result = self._run(None, sys.executable, "-c", "print('ran')")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "ran")
        self.assertNotIn("SEC User-Agent", result.stderr)

    def test_set_runs_server_through_launcher(self) -> None:
        result = self._run(UA, "openbb-mcp", "--help")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SEC User-Agent set", result.stderr)
        self.assertIn("MCP", result.stdout)
        self.assertNotIn(UA, result.stderr + result.stdout)

    def test_set_refuses_non_python_command(self) -> None:
        result = self._run(UA, "true")
        self.assertEqual(result.returncode, sua.EXIT_PATCH_FAILED)
        self.assertIn("not an installed Python console script", result.stderr)


if __name__ == "__main__":
    unittest.main()
