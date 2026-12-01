FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sensor_generator ./sensor_generator

ENV PYTHONUNBUFFERED=1
CMD ["python", "-m", "sensor_generator"]
