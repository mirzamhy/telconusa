FROM python:3.12-slim

WORKDIR /app

COPY hrm-api/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r /app/requirements.txt

COPY hrm-api /app

ENV PYTHONPATH=/app
EXPOSE 8002

CMD ["sh", "-c", "python cli.py akun-demo && python cli.py akun-mitra && uvicorn main:create_app --factory --host 0.0.0.0 --port 8002"]
