# market-mcp

The [OpenBB MCP server](https://pypi.org/project/openbb-mcp-server/) with the Cboe, FRED and SEC
data extensions, packaged as its own Kubernetes Deployment. Its only client is
[home_agents](../home_agents), which connects with ADK's `McpToolset` over streamable HTTP, exposes a
reviewed list of tools by name to its agents, and calls a few tools directly for the daily market
snapshot (index levels, VIX and its term structure, Treasury yields, fed funds, CPI, unemployment).

- Transport: streamable HTTP at `http://<service>:8001/mcp`.
- Exposure: `--allowed-categories cboe,fred,sec`, tool discovery off, so all 111 tools are listed
  directly. The list, with the snapshot mapping, is in [docs/tools.md](docs/tools.md).
- Auth: OpenBB `server_auth`. Every request needs
  `Authorization: Bearer base64(<username>:<password>)`; anything else is a 401.
- Network: ClusterIP Service only, no Ingress; optional NetworkPolicy that admits only home-agents
  pods.
- Data: public market data only. Outbound calls go to `cdn.cboe.com` / `cdn-api.cboe.com` /
  `www.cboe.com`, `api.stlouisfed.org` and `www.sec.gov` / `efts.sec.gov` with the symbols and
  series ids the client asks for.

## Credentials

| What | How OpenBB reads it (from the installed 2.0 source) | Environment variable | Chart values |
|---|---|---|---|
| MCP server auth | `MCPSettings.server_auth`, env `OPENBB_MCP_SERVER_AUTH='["user","pass"]'` (`openbb_mcp_server/models/settings.py`); checked by `TokenAuthProvider` with constant-time compare (`app/auth.py`) | `MARKET_MCP_AUTH_USER`, `MARKET_MCP_AUTH_PASSWORD`; the entrypoint builds `OPENBB_MCP_SERVER_AUTH` from them with JSON escaping and drops the originals | `serverAuth.existingSecret`, `serverAuth.usernameKey`, `serverAuth.passwordKey` (required) |
| FRED API key | Provider credential `fred_api_key`; `CredentialsLoader` picks up any env var whose lower-cased name is a known credential (`openbb_core/app/model/credentials.py`), so no settings file is needed | `FRED_API_KEY` | `fred.enabled`, `fred.existingSecret`, `fred.key` |
| SEC User-Agent | No setting. openbb-sec 2.0.0 hard-codes placeholders: `"my real company name definitelynot@fakecompany.com"` in `utils/definitions.py` (`SEC_HEADERS`, `HEADERS`) and inline in `models/latest_financial_reports.py`, and `"Jesus Window Washing jesus@stainedglass.com"` in `utils/form4.py` (`SEC_HEADERS`). `docker/sec_user_agent.py` replaces them in-process at start (below) | `SEC_USER_AGENT` (`"<Organization> <contact email>"`); unset = OpenBB's placeholder | `sec.enabled`, `sec.existingSecret`, `sec.key` |

Values come only from a Secret created outside the chart, through `secretKeyRef`. The chart refuses
to render without the server auth Secret reference, or with `fred.enabled=true` / `sec.enabled=true`
and no matching Secret reference. The entrypoint refuses to start without server auth. No value is
logged: FRED request URLs in error messages show `api_key=********`.

### SEC User-Agent

SEC EDGAR asks every client to identify itself as `<Organization> <contact email>`. openbb-sec has
no setting for it, the root filesystem is read-only and the value is a secret, so nothing is
rewritten on disk or at build time. With `SEC_USER_AGENT` set:

1. `docker/entrypoint.py` checks the value: one line of printable ASCII, at most 200 characters,
   no leading or trailing whitespace, a space and an email-shaped word, and not one of OpenBB's
   placeholders. Otherwise it refuses to start (exit 64) and says why, without the value.
2. It execs `docker/sec_user_agent.py`, which, in the same process that then serves:
   - updates the three shared header dicts in place (`openbb_sec.utils.definitions.SEC_HEADERS`
     and `HEADERS`, `openbb_sec.utils.form4.SEC_HEADERS`). Every module that imported them holds
     the same dict object, and the urllib range reads in `utils/helpers.py` read
     `SEC_HEADERS["User-Agent"]` at call time;
   - wraps `openbb_core.provider.utils.helpers.amake_request` and `make_request`, the two functions
     every openbb_sec HTTP request goes through (aiohttp and requests), so any request to `sec.gov`
     or a subdomain gets the configured User-Agent on a copy of its headers. That covers the inline
     header in `latest_financial_reports.py` and SEC requests that pass no User-Agent. Cboe and FRED
     requests are untouched.
3. Then it runs the `openbb-mcp` console script in-process and logs only `SEC User-Agent set`.

If a patch target is missing (openbb-sec or openbb-core changed), it refuses to start (exit 70)
rather than send the placeholder. Unset (`sec.enabled=false`, the default), the server runs exactly
as before and SEC requests carry OpenBB's placeholder. Not covered: the Workspace filing-viewer
subprocess that openbb-sec's REST routes can start (`utils/filing_viewer_mcp.py`); it is not an MCP
tool and the MCP server does not start it.

## Build

```bash
make build    # docker build --platform linux/amd64 -t junzhutx/market-mcp:<tag> .
make push     # docker push junzhutx/market-mcp:<tag>
```

The scripts are in `deploy/scripts/` (settings in `common.sh`), the same as home_agents. The image
is built for `linux/amd64` (the cluster nodes) by default, also on an Apple Silicon Mac; override
with `PLATFORM=linux/arm64 make build`. The image is `$IMAGE_REGISTRY/$IMAGE_NAME:$IMAGE_TAG`
(defaults `junzhutx`, `market-mcp`, and `<appVersion>-<git sha>`, with a timestamp instead of the
sha when the working tree has uncommitted changes; the version is `appVersion` in
`deploy/helm/market-mcp/Chart.yaml`). Pass the same `IMAGE_TAG=...` to `make push` and
`make deploy` when the tag would otherwise change between steps (a dirty tree, a new minute).

The image pins every Python package (`requirements.txt` for the direct ones, `requirements.lock`
for all of them) and the base image by digest. It runs `openbb-build` at build time, runs as uid
10001, and needs no write access outside `$HOME=/data` and `/tmp`.

Run it locally the way the cluster does:

```bash
docker run --rm -p 127.0.0.1:8001:8001 --read-only \
  --tmpfs /data:uid=10001,gid=10001 --tmpfs /tmp --cap-drop ALL \
  -e MARKET_MCP_AUTH_USER=dev -e MARKET_MCP_AUTH_PASSWORD=dev-only-password \
  market-mcp:0.1.0
```

Add `-e FRED_API_KEY` (no value: it is taken from your shell) to enable the FRED tools, and
`-e SEC_USER_AGENT` the same way to send your SEC User-Agent.

## Configure the Secret

market-mcp runs in the `home-agents` namespace, next to home_agents (the home-agents chart owns
that namespace; create it first if home_agents is not installed yet).

```bash
kubectl -n home-agents create secret generic market-mcp-auth \
  --from-literal=username=home-agents \
  --from-literal=password="$(openssl rand -base64 32)" \
  --from-literal=fred-api-key="<your FRED key>" \
  --from-literal=sec-user-agent="<Org Name> <contact email>"
```

To add the SEC User-Agent to an existing Secret:

```bash
kubectl -n home-agents patch secret market-mcp-auth --type merge \
  -p '{"stringData":{"sec-user-agent":"<Org Name> <contact email>"}}'
```

The User-Agent is what SEC sees: the organization and a contact address it can reach (for example
`Example Org admin@example.com`). The pod does not start if the key is missing from the Secret, and
the entrypoint refuses a value that is not one line of the form `<Organization> <contact email>`.

The username must not contain `:`. home_agents needs the same username and password to build its
Bearer header. Both pods share the namespace, so home_agents references this same Secret
(`marketMcp.existingSecret: market-mcp-auth`, keys `username` and `password`); there is no second
copy. `deploy/helm/market-mcp/values-homelab.yaml` references exactly these names.

## Deploy

```bash
make deploy   # NAMESPACE=home-agents by default
make smoke    # port-forwards the Service; /mcp without credentials must answer 401
```

`make deploy` runs `deploy/scripts/deploy.sh`: it checks that Secret `market-mcp-auth` exists in
the namespace (only its name; the data is never read) and stops otherwise, then runs
`helm upgrade --install market-mcp deploy/helm/market-mcp -n home-agents -f values-homelab.yaml
--set image.repository=... --set image.tag=... --wait` and waits for the rollout. It does not
create the namespace. Extra helm arguments go to the script directly, e.g.
`deploy/scripts/deploy.sh --set networkPolicy.enabled=true`. `make smoke` sends no credentials;
for a check with them, use `make port-forward` and `make list-tools` (below).

Optional NetworkPolicy (needs a CNI that enforces it): `--set networkPolicy.enabled=true`; by
default it admits pods labelled `app.kubernetes.io/name: home-agents` in namespace
`networkPolicy.namespace` (empty = the release namespace, which is right here: home_agents runs
in the same namespace).

Probes are TCP checks on port 8001. The server has no unauthenticated endpoint, and the probes never
reach Cboe, FRED or SEC. Startup takes about 2 seconds.

home_agents connects to `http://market-mcp:8001/mcp` (same namespace; the full name is
`http://market-mcp.home-agents.svc.cluster.local:8001/mcp`).

## Verify

```bash
make port-forward                                              # svc/market-mcp -> 127.0.0.1:8001
pip install "mcp>=1.25,<2"
export MARKET_MCP_USER=home-agents MARKET_MCP_PASSWORD=...   # from the Secret
make list-tools                                                # 111 tools (python scripts/list-tools.py)
python scripts/list-tools.py --call cboe_index_historical --args '{"symbol": "SPX,VIX"}'
python scripts/list-tools.py --call sec_company_filings --args '{"symbol": "AAPL", "limit": 1}'
python scripts/list-tools.py --call fred_economy_fred_series --args '{"symbol": "DGS10", "start_date": "2026-12-01"}'
python scripts/list-tools.py --call cboe_equity_historical --args '{"symbol": "AAPL"}'
```

The last call failed with HTTP 403 from Cboe's `cdn-api.cboe.com` when this repository was set
up; see [docs/tools.md](docs/tools.md) for which Cboe tools are affected and which work.

## Tests

The tests need no network: SEC requests go to a recording HTTP proxy on 127.0.0.1, and HOME is a
temporary directory. They use `unittest`, so the pinned packages are all they need:

```bash
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt -c requirements.lock
make test     # ruff check . (make lint), then python -m unittest discover -s tests -v
```

`make` uses `.venv/bin/python` and `.venv/bin/ruff` when they exist, else `python3` and `ruff` on
`PATH`.

`tests/test_sec_user_agent.py` checks the User-Agent on the wire for the aiohttp, requests and urllib
paths, in the latest-financial-reports and full-text-search fetchers, that other hosts are left
alone, that invalid values are refused, that a missing patch target stops startup, and that the
list of hard-coded User-Agents in openbb-sec is still the known three (rerun it after any upgrade).

## Layout

| Path | What |
|---|---|
| `Dockerfile`, `requirements.txt`, `requirements.lock` | the pinned image |
| `docker/entrypoint.py` | builds `OPENBB_MCP_SERVER_AUTH`, checks `$HOME` is writable and `SEC_USER_AGENT`, execs the server |
| `docker/sec_user_agent.py` | with `SEC_USER_AGENT` set: replaces openbb-sec's placeholder User-Agent in-process, then runs the server |
| `tests/` | no-network tests (`python -m unittest discover -s tests`) |
| `deploy/helm/market-mcp/` | Deployment, ClusterIP Service, ServiceAccount, optional NetworkPolicy |
| `Makefile`, `deploy/scripts/` | lint, test, build, push, deploy, smoke, port-forward, list-tools |
| `scripts/list-tools.py` | lists tools and input schemas, or calls one tool, with the auth header |
| `docs/tools.md` | the real tool list and the snapshot mapping |
