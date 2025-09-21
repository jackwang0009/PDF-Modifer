#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
日志配置模块 - 统一的日志配置和管理
提供结构化日志记录、文件轮转、多级别日志输出功能
"""

import logging
import logging.handlers
import os
import sys
from datetime import datetime
import json
import traceback
from typing import Dict, Any, Optional


class WindowsSafeRotatingHandler(logging.handlers.RotatingFileHandler):
    """Windows安全的轮转处理器 - 避免文件锁定问题"""
    
    def doRollover(self):
        """
        安全的轮转方法 - 处理Windows文件锁定问题
        """
        try:
            super().doRollover()
        except (OSError, PermissionError) as e:
            # 如果轮转失败，记录警告但继续运行
            import sys
            print(f"警告: 日志轮转失败 - {e}", file=sys.stderr)
            # 清空当前日志文件而不是轮转
            if self.stream:
                self.stream.close()
            try:
                with open(self.baseFilename, 'w', encoding=self.encoding) as f:
                    f.write('')
                if self.stream:
                    self.stream = self._open()
            except Exception as e2:
                print(f"警告: 无法清空日志文件 - {e2}", file=sys.stderr)


class JSONFormatter(logging.Formatter):
    """JSON格式化器 - 输出结构化JSON日志"""
    
    def format(self, record):
        """格式化日志记录为JSON格式"""
        # 基础日志信息
        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "module": record.module,
            "function": record.funcName,
            "line": record.lineno
        }
        
        # 添加异常信息（如果存在）
        if record.exc_info:
            log_entry["exception"] = {
                "type": record.exc_info[0].__name__ if record.exc_info[0] else None,
                "message": str(record.exc_info[1]) if record.exc_info[1] else None,
                "traceback": traceback.format_exception(*record.exc_info)
            }
        
        # 添加额外的自定义字段
        if hasattr(record, 'extra_fields'):
            log_entry.update(record.extra_fields)
        
        # 添加通过extra参数传递的字段
        for key, value in record.__dict__.items():
            if key not in ['name', 'msg', 'args', 'levelname', 'levelno', 'pathname', 'filename',
                          'module', 'lineno', 'funcName', 'created', 'msecs', 'relativeCreated',
                          'thread', 'threadName', 'processName', 'process', 'message', 'exc_info',
                          'exc_text', 'stack_info', 'extra_fields']:
                log_entry[key] = value
        
        # 添加请求相关信息（如果存在）
        if hasattr(record, 'request_id'):
            log_entry["request_id"] = record.request_id
        if hasattr(record, 'user_id'):
            log_entry["user_id"] = record.user_id
        if hasattr(record, 'file_id'):
            log_entry["file_id"] = record.file_id
        if hasattr(record, 'operation'):
            log_entry["operation"] = record.operation
        
        return json.dumps(log_entry, ensure_ascii=False, separators=(',', ':'))

class ColoredFormatter(logging.Formatter):
    """彩色控制台格式化器 - 为不同级别的日志添加颜色"""
    
    # ANSI颜色代码
    COLORS = {
        'DEBUG': '\033[36m',    # 青色
        'INFO': '\033[32m',     # 绿色
        'WARNING': '\033[33m',  # 黄色
        'ERROR': '\033[31m',    # 红色
        'CRITICAL': '\033[35m', # 紫色
        'RESET': '\033[0m'      # 重置
    }
    
    def format(self, record):
        """格式化日志记录，添加颜色"""
        # 获取原始格式化结果
        formatted = super().format(record)
        
        # 添加颜色
        color = self.COLORS.get(record.levelname, self.COLORS['RESET'])
        reset = self.COLORS['RESET']
        
        return f"{color}{formatted}{reset}"

class SystemLogger:
    """系统日志管理器"""
    
    def __init__(self, log_dir: str = "logs"):
        self.log_dir = log_dir
        self.ensure_log_directory()
        self._loggers = {}
        
    def ensure_log_directory(self):
        """确保日志目录存在"""
        if not os.path.exists(self.log_dir):
            os.makedirs(self.log_dir)
            
    def get_logger(self, name: str, level: str = "INFO") -> logging.Logger:
        """
        获取或创建指定名称的日志记录器
        
        Args:
            name: 日志记录器名称
            level: 日志级别 (DEBUG, INFO, WARNING, ERROR, CRITICAL)
            
        Returns:
            配置好的日志记录器
        """
        if name in self._loggers:
            return self._loggers[name]
            
        logger = logging.getLogger(name)
        logger.setLevel(getattr(logging, level.upper(), logging.INFO))
        
        # 避免重复添加处理器
        if logger.handlers:
            logger.handlers.clear()
            
        # 1. 控制台处理器（带颜色）
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.INFO)
        console_formatter = ColoredFormatter(
            '%(asctime)s - %(name)s - %(levelname)s - [%(module)s:%(funcName)s:%(lineno)d] - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        console_handler.setFormatter(console_formatter)
        logger.addHandler(console_handler)
        
        # 2. 详细日志文件处理器（JSON格式）
        detail_log_file = os.path.join(self.log_dir, f"{name}_detailed.log")
        detail_handler = WindowsSafeRotatingHandler(
            detail_log_file, 
            maxBytes=10*1024*1024,  # 10MB
            backupCount=5,
            encoding='utf-8'
        )
        detail_handler.setLevel(logging.DEBUG)
        detail_handler.setFormatter(JSONFormatter())
        logger.addHandler(detail_handler)
        
        # 3. 错误日志文件处理器
        error_log_file = os.path.join(self.log_dir, f"{name}_errors.log")
        error_handler = WindowsSafeRotatingHandler(
            error_log_file,
            maxBytes=5*1024*1024,   # 5MB
            backupCount=3,
            encoding='utf-8'
        )
        error_handler.setLevel(logging.ERROR)
        error_formatter = logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - [%(module)s:%(funcName)s:%(lineno)d] - %(message)s\n'
            '%(pathname)s:%(lineno)d\n'
            '%(message)s\n' + '-'*80,
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        error_handler.setFormatter(error_formatter)
        logger.addHandler(error_handler)
        
        # 4. 运行日志文件处理器（仅INFO级别以上）
        runtime_log_file = os.path.join(self.log_dir, f"{name}_runtime.log")
        runtime_handler = WindowsSafeRotatingHandler(
            runtime_log_file,
            maxBytes=50*1024*1024,  # 50MB
            backupCount=30,  # 保留30个文件
            encoding='utf-8'
        )
        runtime_handler.setLevel(logging.INFO)
        runtime_formatter = logging.Formatter(
            '%(asctime)s - %(levelname)s - %(message)s',
            datefmt='%Y-%m-%d %H:%M:%S'
        )
        runtime_handler.setFormatter(runtime_formatter)
        logger.addHandler(runtime_handler)
        
        self._loggers[name] = logger
        return logger
    
    def get_request_logger(self, request_id: str, operation: str = "unknown") -> 'RequestLogger':
        """
        获取请求专用日志记录器
        
        Args:
            request_id: 请求ID
            operation: 操作类型
            
        Returns:
            请求日志记录器包装器
        """
        logger = self.get_logger("requests")
        return RequestLogger(logger, request_id, operation)

class RequestLogger:
    """请求专用日志记录器包装器"""
    
    def __init__(self, logger: logging.Logger, request_id: str, operation: str):
        self.logger = logger
        self.request_id = request_id
        self.operation = operation
        self.start_time = datetime.now()
        
    def debug(self, msg: str, **extra):
        """记录DEBUG级别日志"""
        self._log(logging.DEBUG, msg, **extra)
        
    def info(self, msg: str, **extra):
        """记录INFO级别日志"""
        self._log(logging.INFO, msg, **extra)
        
    def warning(self, msg: str, **extra):
        """记录WARNING级别日志"""
        self._log(logging.WARNING, msg, **extra)
        
    def error(self, msg: str, **extra):
        """记录ERROR级别日志"""
        self._log(logging.ERROR, msg, **extra)
        
    def critical(self, msg: str, **extra):
        """记录CRITICAL级别日志"""
        self._log(logging.CRITICAL, msg, **extra)
        
    def _log(self, level: int, msg: str, **extra):
        """内部日志记录方法"""
        # 创建日志记录
        record = self.logger.makeRecord(
            self.logger.name, level, __file__, 0, msg, (), None
        )
        
        # 添加请求相关信息
        record.request_id = self.request_id
        record.operation = self.operation
        
        # 添加额外字段
        if extra:
            record.extra_fields = extra
            
        # 处理记录
        self.logger.handle(record)
        
    def log_request_start(self, **context):
        """记录请求开始"""
        self.info(f"请求开始 - {self.operation}", **context)
        
    def log_request_end(self, success: bool = True, **context):
        """记录请求结束"""
        duration = (datetime.now() - self.start_time).total_seconds()
        status = "成功" if success else "失败"
        self.info(f"请求结束 - {self.operation} - {status} - 耗时: {duration:.3f}s", 
                 duration=duration, success=success, **context)

# 全局日志管理器实例
_system_logger = None

def get_system_logger() -> SystemLogger:
    """获取全局日志管理器实例"""
    global _system_logger
    if _system_logger is None:
        _system_logger = SystemLogger()
    return _system_logger

def get_logger(name: str, level: str = "INFO") -> logging.Logger:
    """
    获取日志记录器的便捷函数
    
    Args:
        name: 日志记录器名称
        level: 日志级别
        
    Returns:
        配置好的日志记录器
    """
    return get_system_logger().get_logger(name, level)

class EnhancedLogger:
    """增强的日志记录器，支持额外字段"""
    
    def __init__(self, logger: logging.Logger):
        self.logger = logger
        
    def debug(self, msg: str, **extra):
        """记录DEBUG级别日志，支持额外字段"""
        self.logger.debug(msg, extra=extra)
        
    def info(self, msg: str, **extra):
        """记录INFO级别日志，支持额外字段"""
        self.logger.info(msg, extra=extra)
        
    def warning(self, msg: str, **extra):
        """记录WARNING级别日志，支持额外字段"""
        self.logger.warning(msg, extra=extra)
        
    def error(self, msg: str, exc_info=None, **extra):
        """记录ERROR级别日志，支持额外字段"""
        self.logger.error(msg, exc_info=exc_info, extra=extra)
        
    def critical(self, msg: str, exc_info=None, **extra):
        """记录CRITICAL级别日志，支持额外字段"""
        self.logger.critical(msg, exc_info=exc_info, extra=extra)

def get_enhanced_logger(name: str, level: str = "INFO") -> EnhancedLogger:
    """
    获取增强的日志记录器，支持额外字段
    
    Args:
        name: 日志记录器名称
        level: 日志级别
        
    Returns:
        增强的日志记录器
    """
    base_logger = get_logger(name, level)
    return EnhancedLogger(base_logger)

def log_function_call(logger: logging.Logger):
    """
    函数调用日志装饰器
    
    Args:
        logger: 日志记录器
    """
    def decorator(func):
        def wrapper(*args, **kwargs):
            func_name = func.__name__
            logger.debug(f"调用函数: {func_name}", 
                        function=func_name, 
                        args=str(args)[:200], 
                        kwargs=str(kwargs)[:200])
            
            try:
                start_time = datetime.now()
                result = func(*args, **kwargs)
                duration = (datetime.now() - start_time).total_seconds()
                
                logger.debug(f"函数完成: {func_name} - 耗时: {duration:.3f}s",
                           function=func_name, duration=duration)
                return result
                
            except Exception as e:
                duration = (datetime.now() - start_time).total_seconds()
                logger.error(f"函数异常: {func_name} - {str(e)} - 耗时: {duration:.3f}s",
                           function=func_name, duration=duration, 
                           exception_type=type(e).__name__,
                           exc_info=True)
                raise
                
        return wrapper
    return decorator

def create_audit_log(operation: str, user_id: str = None, resource: str = None, 
                    details: Dict[str, Any] = None) -> Dict[str, Any]:
    """
    创建审计日志条目
    
    Args:
        operation: 操作类型
        user_id: 用户ID
        resource: 资源标识
        details: 详细信息
        
    Returns:
        审计日志条目
    """
    audit_logger = get_logger("audit")
    
    audit_entry = {
        "timestamp": datetime.now().isoformat(),
        "operation": operation,
        "user_id": user_id,
        "resource": resource,
        "details": details or {}
    }
    
    audit_logger.info(f"审计日志: {operation}", extra=audit_entry)
    return audit_entry

def log_system_metrics(metrics: Dict[str, Any]):
    """
    记录系统指标
    
    Args:
        metrics: 系统指标字典
    """
    metrics_logger = get_logger("metrics")
    metrics_logger.info("系统指标", extra=metrics)

# 初始化日志系统
def initialize_logging():
    """初始化日志系统"""
    system_logger = get_system_logger()
    
    # 创建主要的日志记录器
    main_logger = system_logger.get_logger("main")
    main_logger.info("日志系统初始化完成")
    main_logger.info(f"日志目录: {system_logger.log_dir}")
    
    return system_logger

if __name__ == "__main__":
    # 测试日志系统
    initialize_logging()
    
    # 测试不同类型的日志
    logger = get_logger("test")
    
    logger.debug("这是一个调试消息")
    logger.info("这是一个信息消息")
    logger.warning("这是一个警告消息")
    logger.error("这是一个错误消息")
    
    # 测试请求日志
    system_logger = get_system_logger()
    request_logger = system_logger.get_request_logger("test-req-001", "测试操作")
    request_logger.log_request_start(user="test_user")
    request_logger.info("执行测试操作")
    request_logger.log_request_end(success=True)
    
    # 测试审计日志
    create_audit_log("file_upload", "user123", "test.pdf", {"size": 1024})
    
    print("日志系统测试完成！")
