# Restaurant Index: one container, data in /data (map it to appdata on Unraid).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 RI_DATA_DIR=/data PORT=8080 TZ=Europe/Oslo
RUN apt-get update && apt-get install -y --no-install-recommends tzdata && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY app/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ /app/
RUN rm -rf /app/data_local
# Unraid's nobody:users, so files in appdata stay editable from the share
USER 99:100
EXPOSE 8080
VOLUME /data
HEALTHCHECK --interval=5m --timeout=10s CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/api/cities',timeout=8)"
CMD ["python", "-m", "ri", "serve"]
