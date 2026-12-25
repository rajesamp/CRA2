# Linux/amd64. CI verifies both Red Hat manifests and their transparency proofs.
FROM ghcr.io/astral-sh/uv:0.12.16@sha256:6ac5600728c2219355bfd63b3d5e127e42d5ed27b7448b950d8a3573189fa250 AS uv
FROM registry.access.redhat.com/hi/python@sha256:415adab3a452a43278acad932751c0517c1058a4c082f14611e23913d1a0280b AS build
USER 0
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_NO_BUILD=1 UV_CONCURRENT_DOWNLOADS=2 UV_CONCURRENT_INSTALLS=2 \
    PYTHONDONTWRITEBYTECODE=1 GRADIO_ANALYTICS_ENABLED=False \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 CRA2_LANGSMITH_ENABLED=false \
    LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false

# Build with the same interpreter as the runtime. The stdio
# MCP child uses this same venv. All third-party packages must have locked wheels.
COPY pyproject.toml uv.lock README.md ./
COPY cra2 ./cra2
COPY data ./data
COPY evals ./evals
COPY week1 ./week1
COPY week2 ./week2
COPY week3 ./week3
COPY week4 ./week4
# CRA2 source is copied into /app and is importable by the host and MCP child.
# Skip building its wheel here; the third-party dependencies still use the lock.
RUN ["/usr/local/bin/uv", "sync", "--locked", "--no-dev", "--no-install-package", "cra2", "--project", "week2", "--python", "/usr/bin/python3.13"]
# The reviewed archive must be present in the build context. Setup verifies its
# exact size/SHA-256 and every extracted file; runtime never downloads a model.
RUN ["/bin/sh", "-c", "/app/week2/.venv/bin/python -m week1.setup_index && /app/week2/.venv/bin/python -m week2.release_info && rm week1/.cache/models/fast-bge-small-en-v1.5.tar.gz && chmod -R a=rX week1/.cache"]

# Red Hat's Python 3.13 runtime variant has no package installer wheel.
FROM registry.access.redhat.com/hi/python@sha256:bcf00c13135dc5703ca3c3ed56b4d832ba77c50d7aed94037d9ccb55bd67244d AS runtime
WORKDIR /app
COPY --from=build /app /app
ENV PORT=8080 PYTHONDONTWRITEBYTECODE=1 PYTHONNOUSERSITE=1 \
    GRADIO_ANALYTICS_ENABLED=False GRADIO_TEMP_DIR=/tmp/gradio \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 CRA2_LANGSMITH_ENABLED=false \
    LANGSMITH_TRACING=false LANGCHAIN_TRACING_V2=false
USER 65532:65532
RUN ["/app/week2/.venv/bin/python", "-c", "import ssl, sqlite3, ctypes; ctypes.CDLL('libgomp.so.1'); print(ssl.OPENSSL_VERSION, sqlite3.sqlite_version)"]
EXPOSE 8080
# Ephemeral paths are for container verification only. Durable state and IAP
# identity/isolation are deployment gates, not supplied by this image.
ENTRYPOINT ["/app/week2/.venv/bin/python", "-m", "week2.app", "--host", "0.0.0.0", "--memory-file", "/tmp/cra2-state/team-memory.sqlite3", "--audit-file", "/tmp/cra2-owner/audit.sqlite3"]
