FROM genomenexus/gn-annotation-pipeline:1.0.7@sha256:294705a9a80b27ec85a32ccd84e5b664170b2d2a5f60dda44fdb9b9815145858

USER root

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        python3 \
        python3-venv \
    && python3 -m venv /opt/http-wrapper-venv \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /opt/http-wrapper/requirements.txt

RUN /opt/http-wrapper-venv/bin/pip install \
    --no-cache-dir \
    -r /opt/http-wrapper/requirements.txt

COPY app.py /opt/http-wrapper/app.py

EXPOSE 8000

CMD ["/opt/http-wrapper-venv/bin/uvicorn", "app:app", "--app-dir", "/opt/http-wrapper", "--host", "0.0.0.0", "--port", "8000"]
