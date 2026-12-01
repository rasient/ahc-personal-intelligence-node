FROM python:3.12-slim
WORKDIR /app
COPY pyproject.toml README.md LICENSE requirements-runtime.txt ./
COPY src ./src
RUN pip install --no-cache-dir -r requirements-runtime.txt && pip install --no-cache-dir --no-deps . && useradd --create-home --uid 10001 ahc && mkdir /data && chown ahc:ahc /data && chmod 700 /data
USER ahc
ENV AHC_DATA_DIR=/data
VOLUME ["/data"]
ENTRYPOINT ["ahc-node"]
CMD ["serve"]
