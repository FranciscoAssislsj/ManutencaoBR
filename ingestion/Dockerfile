FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY main.py schemas.py ./

RUN useradd --create-home app
USER app


# O Cloud Run define PORT; o functions-framework já escuta nela (padrão 8080).
CMD ["functions-framework", "--target=ingest"]
