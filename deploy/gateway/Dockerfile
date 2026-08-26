FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MUSIC_DNA_AGENT_DATA_DIR=/var/lib/music-dna

WORKDIR /app

COPY pyproject.toml README.md ./
COPY music_dna_agent ./music_dna_agent
COPY cloud_gateway ./cloud_gateway

RUN python -m pip install --no-cache-dir .

RUN useradd --system --uid 10001 --create-home gateway \
    && mkdir -p /var/lib/music-dna \
    && chown -R gateway:gateway /var/lib/music-dna

USER gateway

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "--factory", "cloud_gateway.app:create_app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips=*"]
