# Austin Orr 11/27/2019
# This approach is the fastest to build and yields reasonably
# small images at ~500mb each. The alpine+install variant of this
# pattern is able to reduce each image to ~250MB but takes considerable
# time to build and is considerably more complex for scipy and pandas.

FROM node:26.15-trixie AS frontend
WORKDIR /app
COPY ./nereid/nereid/static/frontend .
RUN npm install . && npm run build
CMD ["bash", "-c", "while true; do sleep 1; done"]


FROM python:3.14.11-trixie AS nereid_install
WORKDIR /nereid
CMD ["bash", "-c", "while true; do sleep 1; done"]


FROM valkey/valkey:9.2.2-alpine3.25 AS redis
COPY nereid/redis.conf /redis.conf
CMD ["valkey-server", "/redis.conf"]


FROM python:3.14.11-alpine3.25 AS flower
RUN apk add --no-cache ca-certificates tzdata && update-ca-certificates
RUN pip install --no-cache-dir redis==8.2.1 flower==2.2.0 "celery[redis]==5.7.0"
ENV PYTHONUNBUFFERED=1 PYTHONHASHSEED=random PYTHONDONTWRITEBYTECODE=1
ENV FLOWER_DATA_DIR=/data
ENV PYTHONPATH=${FLOWER_DATA_DIR}
WORKDIR $FLOWER_DATA_DIR
# Add a user with an explicit UID/GID and create necessary directories
ENV IMG_USER=flower
RUN set -eux; \
    addgroup -g 1000 ${IMG_USER}; \
    adduser -u 1000 -G ${IMG_USER} ${IMG_USER} -D; \
    mkdir -p "$FLOWER_DATA_DIR"; \
    chown ${IMG_USER}:${IMG_USER} "$FLOWER_DATA_DIR"
USER ${IMG_USER}
VOLUME $FLOWER_DATA_DIR
# Default port
EXPOSE 5555
CMD ["celery", "flower"]


FROM python:3.14.11-trixie AS core-env
RUN apt-get update && apt-get install -y build-essential curl
ADD https://astral.sh/uv/0.11.7/install.sh /install.sh
RUN sh /install.sh && rm /install.sh
ENV VIRTUAL_ENV=/opt/venv \
    UV_PYTHON_DOWNLOADS=0 \
    UV_LINK_MODE=copy \
    PATH=/opt/venv/bin:/root/.local/bin/:$PATH
COPY requirements/requirements_worker.txt /requirements_worker.txt
RUN uv venv /opt/venv && \
    uv pip install --no-cache -r /requirements_worker.txt


FROM core-env AS server-env
COPY requirements/requirements_nereid.txt /requirements_nereid.txt
COPY requirements/requirements_server.txt /requirements_server.txt
RUN  uv pip install --no-cache \
    -r /requirements_nereid.txt \
    -r /requirements_server.txt


FROM core-env AS test-env
COPY requirements/requirements_dev.txt /requirements_dev.txt
RUN  uv pip install --no-cache \
    -r /requirements_dev.txt


FROM python:3.14.11-slim-trixie AS core-runtime
WORKDIR /nereid
ENV PYTHONPATH=/nereid
ENV PATH=/opt/venv/bin:$PATH


FROM core-runtime AS celeryworker
# Add a user with an explicit UID/GID and create necessary directories
ENV IMG_USER=celeryworker
RUN addgroup --gid 1000 ${IMG_USER} \
    && adduser --no-create-home --system --disabled-password --uid 1000 --gid 1000 ${IMG_USER}
USER ${IMG_USER}
COPY --from=core-env --chown=${IMG_USER} /opt/venv /opt/venv
COPY --chmod=755 nereid/scripts /
COPY --chown=${IMG_USER}:${IMG_USER} nereid/nereid /nereid/nereid
CMD ["bash", "/run-worker.sh"]


FROM core-runtime AS nereid
COPY --from=server-env /opt/venv /opt/venv
COPY --chmod=755 nereid/scripts /
COPY nereid/nereid /nereid/nereid
COPY --from=frontend /app/dist /nereid/nereid/static/frontend/dist
COPY nereid/gunicorn_conf.py /gunicorn_conf.py
EXPOSE 80
CMD ["bash", "/start.sh"]


FROM core-runtime AS nereid-tests
COPY --from=test-env /opt/venv /opt/venv
# COPY .coveragerc /nereid/.coveragerc
# COPY conftest.py /nereid/conftest.py
COPY pyproject.toml /nereid/pyproject.toml
COPY --chmod=755 nereid/scripts /
## This will make the container wait, doing nothing, but alive
CMD ["bash", "-c", "while true; do sleep 1; done"]


FROM python:3.16-trixie AS nereid-edge
ADD https://astral.sh/uv/install.sh /install.sh
RUN sh /install.sh && rm /install.sh
ENV PATH=/opt/venv/bin:/root/.local/bin/:$PATH
COPY requirements /
RUN uv venv /opt/venv && \
    uv pip install --no-cache -r /requirements_dev_unpinned.txt
COPY nereid/nereid /nereid/nereid
COPY pyproject.toml /nereid/pyproject.toml
COPY --from=frontend /app/dist /nereid/nereid/static/frontend/dist
COPY --chmod=755 nereid/scripts /
WORKDIR /nereid
ENV PYTHONPATH=/nereid


FROM nereid-edge AS nereid-edge-tests
CMD ["bash", "-c", "while true; do sleep 1; done"]


FROM nereid-edge AS celeryworker-edge
ENV C_FORCE_ROOT=1
CMD /run-worker.sh
