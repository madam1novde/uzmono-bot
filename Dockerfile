FROM python:3.11-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Qo'shiqni tovushdan aniqlash (ixtiyoriy): o'rnatilmasa ham bot ishlayveradi
RUN python -m venv /opt/shz && /opt/shz/bin/pip install --no-cache-dir shazamio \
    || echo "shazamio o'rnatilmadi (muhim emas)"

COPY bot.py shz_worker.py ./
CMD ["python", "bot.py"]
