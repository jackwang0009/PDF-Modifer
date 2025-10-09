# 使用Ubuntu基础镜像（Daocloud 国内镜像直连）
FROM docker.m.daocloud.io/library/ubuntu:22.04

# 设置工作目录
WORKDIR /app

# 设置环境变量防止apt交互提示
ENV DEBIAN_FRONTEND=noninteractive

# 安装Python和系统依赖
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    python3-dev \
    gcc \
    g++ \
    && rm -rf /var/lib/apt/lists/*

# 创建python和pip的软链接
RUN ln -sf /usr/bin/python3 /usr/bin/python && \
    ln -sf /usr/bin/pip3 /usr/bin/pip

# 复制pip配置和requirements文件
COPY pip.conf /etc/pip.conf
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制应用代码
COPY backend/ backend/
COPY frontend/ frontend/
COPY run.py .

# 创建非root用户
RUN groupadd -r appuser && useradd -r -g appuser appuser

# 创建必要的目录并设置权限
RUN mkdir -p uploads outputs logs && \
    chown -R appuser:appuser /app

# 设置环境变量
ENV PYTHONPATH=/app
ENV FLASK_APP=run.py
ENV FLASK_ENV=production

# 暴露端口
EXPOSE 5000

USER appuser

# 启动应用
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "4", "--timeout", "120", "run:app"]
