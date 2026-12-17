# Small official Python image (Debian Linux + Python 3.12, without extras)
FROM python:3.12-slim

# All following commands run inside /app in the image
WORKDIR /app

# Install dependencies first: Docker caches this layer, so it is only
# rebuilt when requirements.txt changes, not on every code change
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Then copy the application code and the example profile
COPY app/ app/
COPY alembic.ini .
COPY migrations/ migrations/
COPY profile.example.md .

# Keep the database in its own folder, so a volume can be mounted there
# and the data survives when the container is removed.
# Four slashes = absolute path (/app/data/jobtracker.db).
RUN mkdir data
ENV DATABASE_URL=sqlite:////app/data/jobtracker.db

# Documents the port the API listens on
EXPOSE 8000

# fastapi run = production mode: no auto-reload, listens on all interfaces
CMD ["fastapi", "run", "app/main.py", "--port", "8000"]
