FROM python:3.12-slim

WORKDIR /collector

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY saudi_collector.py uae_collector.py ./

CMD ["python", "saudi_collector.py"]

