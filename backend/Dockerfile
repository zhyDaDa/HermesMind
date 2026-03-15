# Backend Dockerfile with optimized layer caching
FROM python:3.11-slim AS builder
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

COPY requirements.txt /app/requirements.txt
# 升级 pip 并安装依赖（可选：使用清华镜像）
RUN python -m pip install --upgrade pip \
 && pip install --no-cache-dir --user -r /app/requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple

# Final stage: copy only installed packages and app code
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1
ENV PATH=/root/.local/bin:$PATH

# Copy pre-installed packages from builder stage
COPY --from=builder /root/.local /root/.local

# Copy application code (changes frequently)
COPY app /app/app

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
