#!/bin/bash

# 报关单PDF处理系统 - Docker部署脚本
echo "🚀 开始部署报关单PDF处理系统..."

# 检查Docker是否安装
if ! command -v docker &> /dev/null; then
    echo "❌ Docker未安装，请先安装Docker"
    exit 1
fi

if ! command -v docker-compose &> /dev/null; then
    echo "❌ Docker Compose未安装，请先安装Docker Compose"
    exit 1
fi

# 停止现有容器
echo "🛑 停止现有容器..."
docker-compose down

# 构建新镜像
echo "🔨 构建Docker镜像..."
docker-compose build --no-cache

# 创建必要的目录
echo "📁 创建必要的目录..."
mkdir -p uploads outputs logs ssl

# 设置目录权限
echo "🔐 设置目录权限..."
chmod 755 uploads outputs logs
chmod -R 644 frontend/

# 启动服务
echo "🌟 启动服务..."
docker-compose up -d

# 等待服务启动
echo "⏳ 等待服务启动..."
sleep 10

# 检查服务状态
echo "🔍 检查服务状态..."
if curl -f http://localhost/status > /dev/null 2>&1; then
    echo "✅ 部署成功！"
    echo ""
    echo "🎉 服务访问地址："
    echo "   HTTP:  http://localhost"
    echo "   API:   http://localhost/status"
    echo ""
    echo "📊 服务状态："
    docker-compose ps
    echo ""
    echo "📝 查看日志命令："
    echo "   docker-compose logs -f app"
    echo "   docker-compose logs -f nginx"
else
    echo "❌ 部署失败，请检查日志："
    echo "   docker-compose logs app"
    exit 1
fi
