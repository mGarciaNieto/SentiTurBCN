FROM python:3.12-slim

WORKDIR /app

COPY pyproject.toml README.md LICENSE ./
COPY src/ src/
RUN pip install --no-cache-dir '.[dashboard]'

COPY dashboard/ dashboard/

EXPOSE 8501

CMD ["streamlit", "run", "dashboard/main.py", "--server.address=0.0.0.0", "--server.port=8501"]
