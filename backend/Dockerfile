FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements.txt
COPY alembic.ini .
COPY migrations migrations
COPY app app
USER 10001
CMD ["uvicorn","app.main:app","--host","0.0.0.0","--port","8000"]
