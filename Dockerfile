FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    DATABASE_PATH=/data/uniplan.db

WORKDIR /app

RUN groupadd --system uniplan \
    && useradd --system --gid uniplan \
       --home-dir /home/uniplan --create-home \
       --shell /usr/sbin/nologin uniplan \
    && install -d -o uniplan -g uniplan /data

COPY requirements.txt .
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY --chown=uniplan:uniplan app ./app
COPY --chown=uniplan:uniplan migrations ./migrations
COPY --chown=uniplan:uniplan run.py ./run.py

# Allow the unprivileged application user to store uploaded files.
RUN install -d -o uniplan -g uniplan /app/instance
COPY --chown=uniplan:uniplan tests/fixtures/uniplan_ci_seed.db /opt/uniplan-sample.db

COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN chmod 755 /usr/local/bin/docker-entrypoint.sh

USER uniplan

VOLUME ["/data"]
EXPOSE 8000

ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["gunicorn", "--bind=0.0.0.0:8000", "--workers=1", "--threads=4", "--timeout=120", "run:app"]
