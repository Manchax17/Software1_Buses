FROM python:3.12.16-slim
WORKDIR /srv/inference
COPY ai/inference/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt
COPY ai/inference/server.py ai/inference/server.py
COPY backend/src/asistente backend/src/asistente
ENV PYTHONPATH=/srv/inference/backend/src
USER 65532:65532
CMD ["python", "-m", "uvicorn", "ai.inference.server:create_app", "--factory", "--host", "127.0.0.1", "--port", "8091", "--no-access-log"]
