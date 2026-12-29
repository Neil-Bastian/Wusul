FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py ./
COPY data data
COPY static static
# The database must live on a disk that survives restarts, mounted at /data.
ENV WUSUL_DB=/data/wusul.db PRACTICE=1 PORT=8000
RUN mkdir -p /data
EXPOSE 8000
HEALTHCHECK CMD python -c "import os,urllib.request;urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health')"
# One worker only: the app keeps each case's agent run in order inside one process.
CMD uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips "*" --no-access-log
