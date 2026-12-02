FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HILLMERE_AIRGAPPED=1

RUN groupadd -g 10001 recon && \
    useradd -u 10001 -g 10001 -m -s /usr/sbin/nologin recon

WORKDIR /app
COPY config /app/config
COPY recon_gate /app/recon_gate
COPY sample_data /app/sample_data
COPY tests /app/tests

RUN mkdir -p /data/in /data/out && chown -R recon:recon /app /data

USER recon

ENTRYPOINT ["python3", "-m", "recon_gate"]
CMD ["reconcile", "--input-dir", "/data/in", "--output-dir", "/data/out", "--cycle", "2026-11-30", "--gate", "strict"]
