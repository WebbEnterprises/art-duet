# ART · Duet: the trainer, the watch page and the queue in one container. CPU only; no GPU is used.
FROM python:3.13-slim
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 ART_DATA_DIR=/var/data
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu
COPY requirements.txt /app/requirements.txt
RUN pip install -r /app/requirements.txt
COPY . /app
WORKDIR /app
# The host's proxy is the only thing that reaches this port, so its forwarded headers are trusted.
ENV FORWARDED_ALLOW_IPS=*
CMD ["bash", "/app/start.sh"]
