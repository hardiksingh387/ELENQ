FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home --uid 10001 elenq
COPY . .
RUN mkdir -p /data && chown -R elenq:elenq /app /data
USER elenq
ENV ELENQ_ENV=production ELENQ_LISTEN=0.0.0.0:8080 ELENQ_DATABASE_PATH=/data/elenq.sqlite3
EXPOSE 8080
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health',timeout=3)"
CMD ["python","serve.py"]
