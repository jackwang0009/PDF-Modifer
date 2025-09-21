# 报关单PDF智能处理系统

## 🚀 快速部署

### 方法1：一键部署脚本
```bash
# 给脚本执行权限
chmod +x deploy.sh

# 运行部署脚本
./deploy.sh
```

### 方法2：手动部署
```bash
# 1. 构建并启动服务
docker-compose up -d --build

# 2. 检查服务状态
docker-compose ps

# 3. 查看日志
docker-compose logs -f app
```

## 🌐 访问地址

- **主页**: http://localhost
- **API状态**: http://localhost/status
- **上传页面**: http://localhost/upload

## 📁 目录结构

```
├── backend/           # 后端Python代码
├── frontend/          # 前端HTML模板
├── uploads/           # 文件上传目录
├── outputs/           # 处理结果目录
├── logs/              # 日志文件目录
├── Dockerfile         # Docker镜像配置
├── docker-compose.yml # Docker编排配置
├── nginx.conf         # Nginx配置
└── requirements.txt   # Python依赖
```

## 🛠️ 管理命令

```bash
# 启动服务
docker-compose up -d

# 停止服务
docker-compose down

# 重建镜像
docker-compose build --no-cache

# 查看日志
docker-compose logs -f

# 进入应用容器
docker-compose exec app bash

# 清理资源
docker-compose down -v
docker system prune -f
```

## 📊 系统要求

- Docker 20.0+
- Docker Compose 1.29+
- 可用内存: 1GB+
- 磁盘空间: 2GB+

## 🔧 配置说明

### 端口配置
- HTTP: 80 (可在docker-compose.yml中修改)
- 应用端口: 5000 (内部端口)

### 文件上传限制
- 最大文件大小: 20MB
- 支持格式: PDF

### 性能配置
- Gunicorn Workers: 4个
- 超时时间: 120秒
- 连接超时: 300秒

## 🆘 故障排除

### 服务无法启动
```bash
# 检查端口占用
netstat -tlnp | grep :80

# 检查Docker状态
docker-compose ps
docker-compose logs app
```

### 上传文件失败
- 检查uploads目录权限
- 确认文件大小不超过20MB
- 查看应用日志

### 内存不足
- 减少Gunicorn workers数量
- 增加系统内存
- 优化Docker内存限制
