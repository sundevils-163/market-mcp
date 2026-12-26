# AGENTS.md

Conventions for `market-mcp`, for people and coding agents. What it is and how to run it:
[README.md](README.md). The tool list clients are wired against: [docs/tools.md](docs/tools.md).

## Versions

- Pin everything. Direct dependencies are exact pins in `requirements.txt`; the full set is
  `requirements.lock`, installed with `-c`. The base image is pinned by tag and digest.
- An upgrade is one reviewed change: bump `requirements.txt`, regenerate `requirements.lock` with
  `pip freeze` inside the base image, rebuild, rerun `scripts/list-tools.py` (summary and `--json`)
  against the new image, update `docs/tools.md`, and check that every tool home_agents uses still
  exists with the same arguments. Never install an unpinned package in the image.

## Exposure boundary

- `--allowed-categories` in the image's `CMD` is the exposure boundary. It lists only the
  categories in use (`cboe,fred,sec`). A new extension is not exposed until its category is added
  there, its tools are listed in `docs/tools.md`, and the change is reviewed.
- Tool discovery stays off, so the tool list is static and clients choose tools by name.
- The server-level tools (`run_pipeline`, `install_skill`, prompts and resources) are always
  listed. Clients must not expose them. Keep bundled skills disabled
  (`OPENBB_MCP_DEFAULT_SKILLS_DIR=""`) and the root filesystem read-only so `install_skill` cannot
  write anything.
- Do not let the chart override the command or categories.

## Network

- ClusterIP Service only. No Ingress, NodePort or LoadBalancer: home_agents is the only client.
- Server auth is always on. The entrypoint refuses to start without it, and the chart refuses to
  render without the Secret reference.
- Probes are TCP checks. They never call Cboe, FRED or SEC, and must stay that way.

## Secrets

- Credentials come only from an existing Kubernetes Secret through `secretKeyRef`. The chart takes
  the Secret name and key names, never values. Never put a credential in values, a ConfigMap, the
  image, a URL or a command line.
- Never log, print or echo a key or the server auth pair: not in the entrypoint, scripts, error
  messages or docs. `scripts/list-tools.py` reads credentials from the environment only.
- The SEC User-Agent (`SEC_USER_AGENT`) is the operator's contact and comes only from the Secret
  (`sec.existingSecret` / `sec.key`). Never log, print or echo it, never put a real contact in code,
  tests, docs or values (use placeholders such as `Example Org admin@example.com`), and never bake
  it into the image. The chart refuses `env.SEC_USER_AGENT`.
- Only public symbols and series ids leave the cluster. Never send anything about a user to this
  server: it is a public-data service and keeps no per-user state.

## Code style

- Keep the entrypoint tiny: translate environment, check `$HOME`, `exec`. Behavior belongs in
  OpenBB configuration, not in patches to OpenBB.
- The one exception is `docker/sec_user_agent.py`, because openbb-sec has no User-Agent setting. It
  patches in memory only (shared header dicts in place, plus a sec.gov-only wrapper on openbb-core's
  `amake_request` / `make_request`), never files. A missing target must stop startup when
  `SEC_USER_AGENT` is set; never fall back to the placeholder silently. After any openbb-sec or
  openbb-core upgrade, run `python -m unittest discover -s tests` and review any new hard-coded
  User-Agent the tripwire test reports before updating its list.
- Python 3.11+, type hints, `ruff` clean. `helm lint` and `helm template` with
  `values-homelab.yaml` must pass before a change is merged.
