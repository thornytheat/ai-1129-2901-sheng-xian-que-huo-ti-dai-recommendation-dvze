FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
COPY requirements.txt ./
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY src ./src
COPY tests ./tests
COPY sample_data ./sample_data
COPY pyproject.toml ./
USER 10001
EXPOSE 8000
CMD ["uvicorn", "freshbasket.api:app", "--host", "0.0.0.0", "--port", "8000"]
