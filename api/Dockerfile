FROM python:3.12-slim

# curl serve sia per htmx che per healthcheck
RUN apt-get update -qq && apt-get install -y -qq curl && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Layer dipendenze separato — non si ricostruisce se solo i .py cambiano
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# htmx bundled offline (nessuna CDN in mare)
RUN curl -sL https://unpkg.com/htmx.org@1.9.12/dist/htmx.min.js \
         -o /tmp/htmx.min.js

# Copia codice sorgente (base fallback — override dai bind mount in docker-compose)
COPY . .

# Metti htmx nella posizione corretta dopo la COPY
RUN cp /tmp/htmx.min.js /app/static/js/htmx.min.js

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
