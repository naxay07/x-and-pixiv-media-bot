FROM docker.io/library/python:3.14-alpine

# Pixiv animations are converted with ffmpeg, which makes up more than half of the image.
ARG ANIMATIONS=true
RUN case "$ANIMATIONS" in \
      true) apk add --no-cache ffmpeg ;; \
      false) ;; \
      *) echo "ANIMATIONS must be true or false, not '$ANIMATIONS'" >&2; exit 1 ;; \
    esac

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY bot bot

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DATA_FOLDER=/data
RUN mkdir /data /downloads && chown 1000:1000 /data /downloads
USER 1000:1000
CMD ["python", "-m", "bot"]
