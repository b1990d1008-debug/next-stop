# 发布包会把本文件放到根目录；本机的启动方式保持不变。
FROM python:3.12-slim AS builder

COPY --from=ghcr.io/astral-sh/uv:0.8.13 /uv /bin/uv

ENV UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_CACHE=1

WORKDIR /code
# 魔搭单容器只运行 ADK SQLite/内存会话与 FastAPI 网页，不安装未使用的 GCP/BigQuery/PyArrow 重型依赖，
# 并用多阶段构建去除 uv 二进制与缓存，大幅缩小镜像体积以提升阿里云 FC 镜像加速优化稳定性。
RUN uv venv /code/.venv \
    && uv pip install --python /code/.venv/bin/python --no-cache \
       google-adk==2.14.0 litellm==1.96.2 segno==1.6.6 aiohttp==3.14.5 \
    && find /code/.venv -type d -name "__pycache__" -exec rm -rf {} + \
    && find /code/.venv -name "*.pyc" -delete

FROM python:3.12-slim

ENV TZ=Asia/Shanghai \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/code

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends tzdata ca-certificates \
    && ln -snf /usr/share/zoneinfo/Asia/Shanghai /etc/localtime \
    && echo Asia/Shanghai > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /code
COPY --from=builder /code/.venv /code/.venv
COPY app/ ./app/
COPY frontend/ ./frontend/
COPY seed/ ./seed/
COPY scripts/modelscope/entrypoint.py ./scripts/modelscope/entrypoint.py

# 持久目录由平台在运行时挂载，构建阶段不能往里面写。
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD ["/code/.venv/bin/python", "/code/scripts/modelscope/entrypoint.py", "--check"]
CMD ["/code/.venv/bin/python", "/code/scripts/modelscope/entrypoint.py"]
