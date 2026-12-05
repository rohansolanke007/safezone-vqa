FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN chmod +x run_all.sh
# API keys are passed at run time, never baked in:
#   docker run -e GOOGLE_API_KEY=... -v "$PWD/results:/app/results" safezone-vqa
CMD ["./run_all.sh"]
