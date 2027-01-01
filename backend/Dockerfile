FROM python:3.12-slim

WORKDIR /app

# Copy backend dependencies first for better Docker layer caching
COPY backend/requirements.txt backend/requirements-prod.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements-prod.txt

# Copy backend and untouched frontend
COPY backend ./backend
COPY frontend ./frontend

ENV FLASK_ENV=production
ENV PORT=5000

EXPOSE 5000

# 1 worker + 4 threads matches memory:// rate limiter storage until Redis is configured
CMD ["sh", "-c", "gunicorn --chdir backend app:app --bind 0.0.0.0:${PORT} --workers 1 --threads 4 --timeout 60"]
