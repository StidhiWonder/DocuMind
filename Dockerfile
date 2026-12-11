FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md ./
COPY documind ./documind
RUN pip install --no-cache-dir '.[api]' && useradd --uid 10001 --create-home app && mkdir /data && chown app:app /data
USER app
ENV DOCUMIND_HOME=/data
EXPOSE 8000
# Μόνο τοπική χρήση με περιορισμό host port. Ο API server μέσα στο container ακούει στο 0.0.0.0.
CMD ["python", "-c", "import os,uvicorn; from documind.api import create_app; from documind.paths import Paths; from documind.service import DocuMind; Paths.setup_logging(); uvicorn.run(create_app(DocuMind(Paths.database()),os.environ.get('DOCUMIND_API_KEY')),host='0.0.0.0',port=8000,access_log=False)"]
