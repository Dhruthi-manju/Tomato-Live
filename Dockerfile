
# 1. Start with an official Python image
FROM python:3.14-slim

# 2. Set the working directory inside the container
WORKDIR /app

# 3. Configure Python execution
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

# 4. Copy dependency list first
COPY requirements.txt .

# 5. Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# 6. Copy application source code
COPY app/ ./app/

# 7. Copy database migration files
COPY migrations/ ./migrations/
COPY alembic.ini .

# 8. Document the application port
EXPOSE 8000

# 9. Start FastAPI using Uvicorn
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
