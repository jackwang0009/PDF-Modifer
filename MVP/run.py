#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
报税单PDF处理系统启动脚本
"""

import os
import sys

# 添加backend目录到Python路径
current_dir = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.join(current_dir, 'backend')
sys.path.insert(0, backend_dir)

# 设置工作目录
os.chdir(current_dir)

from backend.app import app

if __name__ == '__main__':
    print("=" * 60)
    print("报税单PDF处理系统")
    print("=" * 60)
    print("系统启动中...")
    print(f"工作目录: {current_dir}")
    print(f"访问地址: http://localhost:5000")
    print(f"上传目录: {os.path.join(current_dir, 'uploads')}")
    print(f"输出目录: {os.path.join(current_dir, 'outputs')}")
    print("=" * 60)
    
    # 开发环境使用Flask开发服务器
    # 生产环境使用Gunicorn
    if os.getenv('FLASK_ENV') == 'development':
        app.run(debug=True, host='0.0.0.0', port=5000)
    else:
        # Gunicorn会直接使用app对象，不需要调用run()
        pass
