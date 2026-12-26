FROM hub.rat.dev/library/python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple \
    PIP_TRUSTED_HOST=pypi.tuna.tsinghua.edu.cn \
    OMP_NUM_THREADS=4 \
    ORT_DISABLE_CPU_SPINNING=1

RUN pip install --no-cache-dir \
        numpy==2.4.6 \
        onnxruntime==1.32.0 \
        tokenizers==0.22.2

WORKDIR /app
COPY local_embedding_server.py /app/server.py

EXPOSE 8099
CMD ["python", "/app/server.py", "--model-dir", "/models", "--host", "0.0.0.0", "--port", "8099", "--threads", "4", "--log", "/tmp/embedding.log"]
