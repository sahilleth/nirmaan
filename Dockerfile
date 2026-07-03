FROM python:3.12-slim

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY viewer ./viewer
COPY demo ./demo
RUN pip install --no-cache-dir -e ".[dev]" && chmod +x /app/demo

ENV NIRMAAN_WORKSPACE=/workspace
WORKDIR /workspace

ENTRYPOINT ["nirmaan"]
CMD ["demo"]
