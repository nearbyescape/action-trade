FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY action_trade action_trade
RUN useradd -m app && mkdir /data && chown app /data
USER app
ENV HOST=0.0.0.0 DATA_DIR=/data
EXPOSE 8000
HEALTHCHECK --start-period=2m --interval=1m CMD python -c "import urllib.request as u,os,base64 as b;u.urlopen(u.Request('http://127.0.0.1:8000/health',headers={'Authorization':'Basic '+b.b64encode(('admin:'+os.environ['APP_PASSWORD']).encode()).decode()}),timeout=5)"
CMD ["python", "-m", "action_trade"]
