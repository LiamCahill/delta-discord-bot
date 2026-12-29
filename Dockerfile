FROM python:3.11-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY bot.py .
COPY cogs/ cogs/
COPY db/ db/

# Python ignores Docker's default stop signal here, so stopping took 10 seconds and a force-kill.
STOPSIGNAL SIGINT

CMD ["python", "bot.py"]
