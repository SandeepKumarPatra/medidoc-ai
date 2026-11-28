FROM python:3.12-slim

WORKDIR /app

# curl for the healthcheck, libgomp1 for onnxruntime (Silero VAD)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

# Dependencies first for layer caching. Build context is ./voice
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY app/ /app/app/

EXPOSE 7860

HEALTHCHECK --interval=15s --timeout=5s --retries=5 \
    CMD curl -fs http://localhost:7860/health || exit 1

# NOTE: WebRTC (UDP/ICE) from a container on Docker Desktop for Windows may
# not connect. For the demo run the service on the host (see README / report).
CMD ["uvicorn", "app.server:app", "--host", "0.0.0.0", "--port", "7860"]
