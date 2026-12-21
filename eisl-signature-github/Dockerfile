FROM python:3.12.16-slim
WORKDIR /app
RUN groupadd --system --gid 10001 eisl && useradd --system --uid 10001 --gid eisl eisl && mkdir -p /data && chown eisl:eisl /data
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py manage.py entrypoint.py ./
COPY static ./static
USER 10001:10001
ENV DATA_DIR=/data PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 AUTH_MODE=pilot GRAPH_ENABLED=0
EXPOSE 8765
CMD ["python","entrypoint.py"]
