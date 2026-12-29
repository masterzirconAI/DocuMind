FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng poppler-utils ffmpeg curl \
        libreoffice-writer-nogui libreoffice-calc-nogui libreoffice-impress-nogui fonts-dejavu fonts-liberation2 fonts-noto-core fonts-noto-cjk fonts-crosextra-carlito fonts-crosextra-caladea \
    && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home --uid 10001 documind && mkdir -p /data/storage && chown documind:documind /data/storage
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt boto3 azure-storage-blob
COPY --chown=documind:documind . .
RUN chmod +x /app/docker-entrypoint.sh
USER documind
EXPOSE 8000
# Health checks are defined per service (api / worker / beat) in docker-compose.prod.yml.
ENTRYPOINT ["/app/docker-entrypoint.sh"]
CMD ["api"]
