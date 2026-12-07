FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY pyproject.toml ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir .

COPY alembic.ini ./
COPY alembic/ ./alembic/
COPY scripts/seed_prod.py scripts/seed_operativa.py scripts/seed_guard.py \
     scripts/seed_escenarios.py scripts/seed_escenario_control.py \
     scripts/seed_escenario_datos.py scripts/seed_escenario_manifiesto.py ./scripts/

USER 10001:10001
CMD ["python", "-m", "uvicorn", "main:app", "--app-dir", "/app/src", "--host", "0.0.0.0", "--port", "8003"]
