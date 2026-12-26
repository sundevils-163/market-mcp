# syntax=docker/dockerfile:1
# OpenBB MCP server (cboe, fred, sec) for home_agents. Build from the repository root:
#   docker build -t market-mcp:0.1.0 .
# No secrets are baked in: server auth, the FRED key and the SEC User-Agent come from the environment
# at run time.

ARG PYTHON_IMAGE=python:3.11.18-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d

FROM ${PYTHON_IMAGE} AS builder
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
COPY requirements.txt requirements.lock /build/
RUN pip install -r /build/requirements.txt -c /build/requirements.lock
# Build OpenBB's static Python package (openbb/package) now, so nothing ever tries to write into
# site-packages at run time. The MCP server itself serves openbb-core's REST app and does not import
# the static package, but anything that runs `import openbb` would otherwise auto-build on first use.
# HOME is a throwaway directory so no settings file from the build leaks into the image.
RUN HOME=/tmp/build-home openbb-build \
 && python -m compileall -q /opt/venv/lib \
 && rm -rf /tmp/build-home

FROM ${PYTHON_IMAGE}
RUN groupadd --system --gid 10001 app \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --home-dir /data \
      --shell /usr/sbin/nologin app \
 && mkdir -p /data && chown 10001:10001 /data
COPY --from=builder /opt/venv /opt/venv
# entrypoint.py execs the server; with SEC_USER_AGENT set it runs it through sec_user_agent.py,
# which replaces openbb-sec's placeholder SEC User-Agent in-process (nothing is written to disk).
COPY docker/entrypoint.py docker/sec_user_agent.py /app/

# HOME holds OpenBB's settings files (~/.openbb_platform) and caches (~/OpenBBUserData/cache).
# In Kubernetes it is an emptyDir, so the root filesystem can stay read-only.
#   OPENBB_MCP_DEFAULT_SKILLS_DIR=""   no bundled skills: nothing to read, install_skill has no target
#   OPENBB_MCP_ENABLE_CLI_TOOLS=false  no openbb-cli dispatch tools (openbb-cli is not installed anyway)
#   *_CACHE_SIZE*                      keep the disk caches well inside the emptyDir size limit
ENV PATH=/opt/venv/bin:$PATH \
    HOME=/data \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OPENBB_MCP_DEFAULT_SKILLS_DIR="" \
    OPENBB_MCP_ENABLE_CLI_TOOLS=false \
    OPENBB_SEC_CACHE_SIZE_LIMIT=512MB \
    OPENBB_FRED_DISK_CACHE_SIZE=134217728

USER 10001
WORKDIR /data
EXPOSE 8001
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s \
  CMD python -c "import socket; socket.create_connection(('127.0.0.1', 8001), 3).close()"

# The allowed categories are the exposure boundary: only these routers become tools. Tool discovery
# is off, so every allowed tool is listed directly and clients pick theirs by name.
ENTRYPOINT ["python", "/app/entrypoint.py"]
CMD ["openbb-mcp", "--host", "0.0.0.0", "--port", "8001", "--transport", "streamable-http", \
     "--allowed-categories", "cboe,fred,sec", "--tool-discovery", "false"]
