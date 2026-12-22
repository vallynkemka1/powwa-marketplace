FROM python:3.14-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Member data lives on the /data volume so it survives restarts and redeploys.
    DATABASE_URL=sqlite:////data/marketplace.db \
    UPLOAD_DIR=/data/uploads \
    # The API is only reachable inside the container; Streamlit is the public port.
    API_URL=http://127.0.0.1:8000 \
    PORT=8501

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app ./app
COPY frontend ./frontend
COPY docker/start.sh ./start.sh
RUN chmod +x start.sh && mkdir -p /data

VOLUME /data
EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/_stcore/health', timeout=4)"

CMD ["./start.sh"]
