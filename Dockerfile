FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ ./app/
COPY evaluation/cases.json evaluation/fresh.json evaluation/unseen.json evaluation/validation.json evaluation/holdout050.json evaluation/holdout061.json ./evaluation/
COPY benchmark.py .
COPY tests/ ./tests/
# A checkout with umask 077 must also be readable by the runtime user.
RUN chmod -R a+rX /app
USER 10001:10001
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
