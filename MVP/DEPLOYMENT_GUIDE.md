# PDF 处理系统部署指南

## 🏗️ 系统架构

PDF 处理系统现在采用极简架构设计：

- **单容器应用**：只包含 PDF 处理核心功能
- **无需认证**：用户可以直接使用所有功能
- **直接访问**：应用直接暴露在 5000 端口

## 📋 系统要求

- Docker 20.10+
- Docker Compose 2.0+
- 2GB+ 可用内存
- 10GB+ 可用磁盘空间

## 🚀 快速部署

### 1. 准备环境

```bash
# 克隆或下载项目到服务器
cd /www/wwwroot/PDF-Modifer/MVP

# 确保必要的目录存在
mkdir -p uploads outputs logs
chmod 755 uploads outputs logs
```

### 2. 构建和启动

```bash
# 停止已有容器（如果存在）
docker-compose down

# 构建镜像
docker-compose build --no-cache

# 启动服务
docker-compose up -d

# 查看启动状态
docker-compose ps
```

### 3. 验证部署

```bash
# 检查应用状态
curl http://localhost:5000/status

# 查看应用日志
docker-compose logs -f pdf-app
```

## 🔍 服务访问

- **主应用**: http://localhost:5000
- **API状态**: http://localhost:5000/status
- **文件上传**: http://localhost:5000/upload

## 🐛 故障排除

### 容器无法启动

```bash
# 查看详细日志
docker-compose logs pdf-app

# 检查端口占用
netstat -tlnp | grep :5000

# 重新构建镜像
docker-compose build --no-cache pdf-app
```

### 文件上传失败

```bash
# 检查目录权限
ls -la uploads/ outputs/

# 修复权限
chmod 755 uploads outputs
chown -R 1000:1000 uploads outputs
```

### 性能问题

```bash
# 查看容器资源使用
docker stats pdf-app

# 查看系统资源
free -h
df -h
```

## 📊 监控和维护

### 日志管理

```bash
# 查看实时日志
docker-compose logs -f pdf-app

# 查看特定数量的日志行
docker-compose logs --tail=100 pdf-app

# 清理旧日志
docker-compose down && docker system prune -f
```

### 备份数据

```bash
# 备份上传文件和输出文件
tar -czf backup-$(date +%Y%m%d).tar.gz uploads/ outputs/

# 备份日志
tar -czf logs-backup-$(date +%Y%m%d).tar.gz logs/
```

### 更新应用

```bash
# 拉取最新代码
git pull origin main

# 重新构建和部署
docker-compose down
docker-compose build --no-cache
docker-compose up -d
```

## 🚀 生产环境优化

### 使用生产配置

```bash
# 使用生产环境配置
docker-compose -f docker-compose.prod.yaml up -d
```

### 性能调优

1. **增加资源限制**：
   - 在 docker-compose.yaml 中添加 memory 和 cpu 限制

2. **启用文件清理**：
   - 设置定时任务清理旧的上传和输出文件

3. **监控设置**：
   - 配置应用性能监控
   - 设置磁盘空间告警

## 📝 维护计划

### 日常维护

- 检查容器状态：`docker-compose ps`
- 查看日志：`docker-compose logs --tail=50 pdf-app`
- 清理临时文件：定期清理 uploads/ 和 outputs/ 目录

### 定期维护

- 每周备份重要数据
- 每月检查和清理 Docker 镜像
- 每季度更新系统依赖

## 🆘 紧急恢复

### 快速恢复服务

```bash
# 强制重启所有服务
docker-compose down --remove-orphans
docker-compose up -d --force-recreate

# 如果仍有问题，完全重置
docker system prune -af
docker-compose build --no-cache
docker-compose up -d
```

### 数据恢复

```bash
# 从备份恢复文件
tar -xzf backup-YYYYMMDD.tar.gz

# 修复权限
chmod 755 uploads outputs
chown -R 1000:1000 uploads outputs
```

## 🔒 安全建议

1. **网络安全**：
   - 使用防火墙限制访问端口
   - 考虑在 nginx 或其他反向代理后运行

2. **文件安全**：
   - 定期扫描上传的文件
   - 设置文件大小和类型限制

3. **系统安全**：
   - 保持 Docker 和系统更新
   - 使用非 root 用户运行容器