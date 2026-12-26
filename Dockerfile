FROM docker.io/library/python:3.14-alpine

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY bot bot

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_FOLDER=/data
RUN mkdir /data /downloads && chown 1000:1000 /data /downloads
USER 1000:1000
CMD ["python", "-m", "bot"]
