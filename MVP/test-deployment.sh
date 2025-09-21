#!/bin/bash

# 快速测试Docker部署脚本
echo "🧪 测试Docker部署..."

# 检查必要文件
echo "📋 检查必要文件..."
required_files=("Dockerfile" "docker-compose.yml" "requirements.txt" "run.py" "nginx.conf")

for file in "${required_files[@]}"; do
    if [ ! -f "$file" ]; then
        echo "❌ 缺少必要文件: $file"
        exit 1
    else
        echo "✅ 找到: $file"
    fi
done

# 检查目录结构
echo "📁 检查目录结构..."
required_dirs=("backend" "frontend" "uploads" "outputs" "logs")

for dir in "${required_dirs[@]}"; do
    if [ ! -d "$dir" ]; then
        echo "❌ 缺少目录: $dir"
        exit 1
    else
        echo "✅ 找到目录: $dir"
    fi
done

# 测试Docker构建（仅构建，不运行）
echo "🔨 测试Docker镜像构建..."
if docker build -t pdf-processor-test . > /dev/null 2>&1; then
    echo "✅ Docker镜像构建成功"
    
    # 清理测试镜像
    docker rmi pdf-processor-test > /dev/null 2>&1
else
    echo "❌ Docker镜像构建失败"
    exit 1
fi

echo "🎉 部署测试完成！一切准备就绪！"
echo "💡 运行以下命令开始部署："
echo "   chmod +x deploy.sh && ./deploy.sh"
