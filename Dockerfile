# syntax=docker/dockerfile:1
FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY src ./src
COPY config ./config
COPY scripts ./scripts
# Optional build secret "ca": a corporate/proxy CA bundle, used only during this step.
RUN --mount=type=secret,id=ca,required=false \
    sh -c 'if [ -s /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; pip install --no-cache-dir ".[pg]"'
ENV PANOPTICON_DATA=/data \
    PANOPTICON_SOURCES=/app/config/sources.yaml
CMD ["bash", "scripts/daily.sh"]
