# Build from a context made by git archive. Supply a digest-pinned Linux Python image.
ARG PYTHON_IMAGE
FROM ${PYTHON_IMAGE}
ARG PYTHON_IMAGE
ARG MANA_BUILD_COMMIT
ARG MANA_BUILD_UNCOMMITTED=0
ENV MANA_BENCH_BUILD_COMMIT=${MANA_BUILD_COMMIT} MANA_BENCH_BUILD_UNCOMMITTED=${MANA_BUILD_UNCOMMITTED} MANA_BENCH_BASE_IMAGE=${PYTHON_IMAGE}
RUN apt-get update && apt-get install -y --no-install-recommends git ripgrep ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
RUN pip install --no-cache-dir . && rm -rf /build/src
WORKDIR /workspace
