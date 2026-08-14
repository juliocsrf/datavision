# DataVision · yolo-service — YOLO próprio para rodar em nuvem
# Build:  docker build -t datavision-yolo .
# Run:    docker run -p 8400:8400 -e DV_YOLO_WEIGHTS=/models/epi.pt -v ./models:/models datavision-yolo
# Nuvem:  publique a imagem no registry e suba em OCI Container Instances / Cloud Run / ECS Fargate.
FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app.py .
ENV DV_YOLO_WEIGHTS=epi.pt
EXPOSE 8400
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8400"]
