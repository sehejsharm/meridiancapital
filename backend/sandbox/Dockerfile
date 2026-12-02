# Strategy sandbox prototype (docs/adr/0002-strategy-sandboxing.md). PROTOTYPE ONLY:
# nothing on the VM builds or runs this image, and it carries no program of the owner's.
#
# The image holds the interpreter and the strategy file, nothing else: no credentials,
# no broker SDK, no shell tools beyond the base image's. Everything that makes it a
# sandbox is in how it is run (run.sh): no network or the gateway only, a read-only
# root, a tmpfs /tmp, one writable /out, CPU/memory/process limits, no capabilities,
# a non-root user.
#
# The base image is a build argument so a mirror can be used where Docker Hub rate-limits:
#   docker build --build-arg BASE_IMAGE=mirror.gcr.io/library/python:3.11-slim ...
ARG BASE_IMAGE=python:3.11-slim
FROM ${BASE_IMAGE}

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONNOUSERSITE=1

# A fixed, unprivileged user that owns nothing in the image.
RUN groupadd --system --gid 10001 strategy \
 && useradd --system --uid 10001 --gid 10001 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin strategy

WORKDIR /app
COPY --chown=root:root --chmod=0444 toy_strategy.py probe.py /app/

USER 10001:10001
ENTRYPOINT ["python", "-I", "/app/toy_strategy.py"]
