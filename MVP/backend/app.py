#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
报税单PDF处理系统 - Flask Web应用
提供文件上传、PDF解析、商品信息展示和PDF修改功能
"""

from flask import Flask, request, jsonify, render_template, send_file, flash, redirect, url_for, session
from werkzeug.utils import secure_filename
import os
import json
import uuid
from datetime import datetime, timedelta
import traceback
import time
# from dotenv import load_dotenv  # 暂时注释掉，因为不是必需的

from pdf_parser import TaxFormParser
from pdf_modifier import TaxFormModifier
from logger_config import get_logger, get_system_logger, create_audit_log

# 获取项目根目录
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

app = Flask(__name__, 
           template_folder='../frontend/templates',
           static_folder='../frontend/static')

# 应用配置
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=7)  # 会话有效期7天

# 认证功能已删除

# 初始化日志系统
system_logger = get_system_logger()
app_logger = get_logger("app", "INFO")
api_logger = get_logger("api", "DEBUG")
file_logger = get_logger("file_operations", "DEBUG")

# 记录应用启动
app_logger.info("PDF处理系统启动中...")

# 配置文件路径
# 获取项目根目录的绝对路径
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOAD_FOLDER = os.path.join(PROJECT_ROOT, 'uploads')
OUTPUT_FOLDER = os.path.join(PROJECT_ROOT, 'outputs')
ALLOWED_EXTENSIONS = {'pdf'}

# 确保目录存在
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(OUTPUT_FOLDER, exist_ok=True)

app_logger.info(f"文件目录配置完成 - 上传目录: {os.path.abspath(UPLOAD_FOLDER)}, 输出目录: {os.path.abspath(OUTPUT_FOLDER)}")

def allowed_file(filename):
    """检查文件扩展名是否允许"""
    result = '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS
    file_logger.debug(f"文件类型检查: {filename} - {'允许' if result else '不允许'}")
    return result

# 添加请求日志中间件
@app.before_request
def log_request():
    """记录每个请求的开始"""
    request_id = str(uuid.uuid4())[:8]
    request.request_id = request_id
    request.start_time = time.time()
    
    # 获取客户端IP
    client_ip = request.environ.get('HTTP_X_REAL_IP', request.remote_addr)
    
    api_logger.info(f"请求开始 - {request.method} {request.path}",
                   extra={
                       "request_id": request_id,
                       "method": request.method,
                       "path": request.path,
                       "client_ip": client_ip,
                       "user_agent": request.headers.get('User-Agent', ''),
                       "content_type": request.headers.get('Content-Type', ''),
                       "content_length": request.headers.get('Content-Length', 0)
                   })

@app.after_request
def log_response(response):
    """记录每个请求的结束"""
    if hasattr(request, 'request_id'):
        duration = time.time() - getattr(request, 'start_time', time.time())
        
        # 安全获取响应大小（处理文件下载的direct_passthrough模式）
        try:
            response_size = len(response.get_data())
        except RuntimeError:
            # 文件下载时无法获取响应大小，使用-1表示未知
            response_size = -1
        
        api_logger.info(f"请求结束 - {request.method} {request.path} - {response.status_code}",
                       extra={
                           "request_id": request.request_id,
                           "status_code": response.status_code,
                           "duration": round(duration, 3),
                           "response_size": response_size
                       })
    return response

@app.route('/')
def index():
    """主页"""
    app_logger.info("访问主页")
    return render_template('index.html')

@app.route('/upload', methods=['GET', 'POST'])
def upload_file():
    """文件上传处理"""
    if request.method == 'GET':
        app_logger.debug("显示文件上传页面")
        return render_template('upload.html')
    
    # 认证功能已删除 - 直接允许上传
    
    request_id = getattr(request, 'request_id', 'unknown')
    client_ip = request.environ.get('HTTP_X_REAL_IP', request.remote_addr)
    
    try:
        file_logger.info(f"开始文件上传处理 - 请求ID: {request_id}")
        
        # 检查是否有文件
        if 'file' not in request.files:
            file_logger.warning(f"上传请求中没有文件 - 请求ID: {request_id}")
            return jsonify({
                'success': False,
                'message': '没有选择文件'
            }), 400
        
        file = request.files['file']
        original_filename = file.filename if file else ''
        
        # 检查文件名
        if not original_filename or original_filename == '':
            file_logger.warning(f"文件名为空 - 请求ID: {request_id}")
            return jsonify({
                'success': False,
                'message': '没有选择文件'
            }), 400
        
        # 记录文件信息
        file_size = len(file.read())
        file.seek(0)  # 重置文件指针
        
        file_logger.info(f"接收到上传文件: {original_filename}, 大小: {file_size} bytes - 请求ID: {request_id}",
                        extra={
                            "original_filename": original_filename,
                            "file_size": file_size,
                            "client_ip": client_ip
                        })
        
        # 检查文件类型
        if not allowed_file(original_filename):
            file_logger.warning(f"不支持的文件类型: {original_filename} - 请求ID: {request_id}")
            create_audit_log("file_upload_rejected", None, original_filename, 
                           {"reason": "unsupported_file_type", "file_size": file_size})
            return jsonify({
                'success': False,
                'message': '只允许上传PDF文件'
            }), 400
        
        # 检查文件大小
        if file_size > app.config['MAX_CONTENT_LENGTH']:
            file_logger.warning(f"文件过大: {original_filename}, 大小: {file_size} bytes - 请求ID: {request_id}")
            create_audit_log("file_upload_rejected", None, original_filename,
                           {"reason": "file_too_large", "file_size": file_size})
            return jsonify({
                'success': False,
                'message': f'文件过大，最大允许{app.config["MAX_CONTENT_LENGTH"]/1024/1024}MB'
            }), 413
        
        # 生成唯一文件名
        original_filename_secure = secure_filename(original_filename)
        unique_id = str(uuid.uuid4())
        filename = f"{unique_id}_{original_filename_secure}"
        filepath = os.path.join(UPLOAD_FOLDER, filename)
        
        file_logger.debug(f"生成文件存储路径: {filepath} - 请求ID: {request_id}")
        
        # 保存文件
        start_time = time.time()
        file.save(filepath)
        save_duration = time.time() - start_time
        
        # 验证文件已正确保存
        if not os.path.exists(filepath):
            file_logger.error(f"文件保存失败，文件不存在: {filepath} - 请求ID: {request_id}")
            raise Exception("文件保存失败")
        
        actual_size = os.path.getsize(filepath)
        if actual_size != file_size:
            file_logger.error(f"文件保存后大小不匹配: 期望 {file_size}, 实际 {actual_size} - 请求ID: {request_id}")
            
        file_logger.info(f"文件保存成功: {filepath}, 耗时: {save_duration:.3f}s - 请求ID: {request_id}",
                        extra={
                            "unique_id": unique_id,
                            "saved_filename": filename,
                            "save_duration": save_duration,
                            "saved_size": actual_size
                        })
        
        # 创建审计日志
        create_audit_log("file_upload_success", None, unique_id, {
            "original_filename": original_filename,
            "saved_filename": filename,
            "file_size": actual_size,
            "client_ip": client_ip,
            "save_duration": save_duration
        })
        
        # 返回文件信息
        response_data = {
            'success': True,
            'message': '文件上传成功',
            'file_id': unique_id,
            'filename': original_filename,
            'filepath': filepath
        }
        
        file_logger.info(f"文件上传完成，返回响应 - 请求ID: {request_id}")
        return jsonify(response_data)
        
    except Exception as e:
        error_msg = str(e)
        file_logger.error(f"文件上传异常: {error_msg} - 请求ID: {request_id}",
                         extra={
                             "original_filename": original_filename,
                             "client_ip": client_ip,
                             "error_type": type(e).__name__
                         },
                         exc_info=True)
        
        create_audit_log("file_upload_error", None, original_filename, {
            "error": error_msg,
            "client_ip": client_ip
        })
        
        return jsonify({
            'success': False,
            'message': f'上传失败: {error_msg}'
        }), 500

@app.route('/parse/<file_id>')
def parse_pdf(file_id):
    """解析PDF文件"""
    request_id = getattr(request, 'request_id', 'unknown')
    pdf_logger = get_logger("pdf_processing")
    
    try:
        pdf_logger.info(f"开始PDF解析 - 文件ID: {file_id} - 请求ID: {request_id}")
        
        # 查找上传的文件
        upload_files = [f for f in os.listdir(UPLOAD_FOLDER) if f.startswith(file_id)]
        
        if not upload_files:
            pdf_logger.warning(f"PDF文件不存在 - 文件ID: {file_id} - 请求ID: {request_id}")
            return jsonify({
                'success': False,
                'message': '文件不存在'
            }), 404
        
        filepath = os.path.join(UPLOAD_FOLDER, upload_files[0])
        file_size = os.path.getsize(filepath)
        
        pdf_logger.info(f"找到PDF文件: {upload_files[0]}, 大小: {file_size} bytes - 请求ID: {request_id}",
                       extra={
                           "file_id": file_id,
                           "found_filename": upload_files[0],
                           "file_path": filepath,
                           "file_size": file_size
                       })
        
        # 解析PDF
        start_time = time.time()
        parser = TaxFormParser()
        result = parser.parse_pdf(filepath)
        parse_duration = time.time() - start_time
        
        if result.get('success', False):
            items_count = len(result.get('items', []))
            pdf_logger.info(f"PDF解析成功 - 文件ID: {file_id}, 解析出{items_count}个商品, 耗时: {parse_duration:.3f}s - 请求ID: {request_id}",
                           extra={
                               "items_count": items_count,
                               "parse_duration": parse_duration,
                               "totals_found": bool(result.get('totals', {})),
                               "additional_info": bool(result.get('additional_info', {}))
                           })
        else:
            pdf_logger.error(f"PDF解析失败 - 文件ID: {file_id}, 错误: {result.get('message', '未知错误')} - 请求ID: {request_id}",
                           extra={"parse_duration": parse_duration})
        
        # 保存解析结果
        result_file = os.path.join(OUTPUT_FOLDER, f"{file_id}_parsed.json")
        save_start = time.time()
        
        with open(result_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        
        save_duration = time.time() - save_start
        result_file_size = os.path.getsize(result_file)
        
        pdf_logger.debug(f"解析结果已保存: {result_file}, 大小: {result_file_size} bytes, 耗时: {save_duration:.3f}s - 请求ID: {request_id}",
                        extra={
                            "result_file_path": result_file,
                            "result_file_size": result_file_size,
                            "save_duration": save_duration
                        })
        
        # 创建审计日志
        create_audit_log("pdf_parse_complete", None, file_id, {
            "filename": upload_files[0],
            "items_parsed": len(result.get('items', [])),
            "parse_duration": parse_duration,
            "success": result.get('success', False)
        })
        
        return jsonify(result)
        
    except Exception as e:
        error_msg = str(e)
        pdf_logger.error(f"PDF解析异常: {error_msg} - 文件ID: {file_id} - 请求ID: {request_id}",
                        extra={
                            "error_type": type(e).__name__,
                            "file_id": file_id
                        },
                        exc_info=True)
        
        create_audit_log("pdf_parse_error", None, file_id, {
            "error": error_msg,
            "error_type": type(e).__name__
        })
        
        return jsonify({
            'success': False,
            'message': f'解析失败: {error_msg}'
        }), 500

@app.route('/items/<file_id>')
def get_items(file_id):
    """获取商品信息页面"""
    try:
        # 读取解析结果
        result_file = os.path.join(OUTPUT_FOLDER, f"{file_id}_parsed.json")
        
        if not os.path.exists(result_file):
            flash('请先上传并解析PDF文件', 'error')
            return redirect(url_for('upload_file'))
        
        with open(result_file, 'r', encoding='utf-8') as f:
            parsed_data = json.load(f)
        
        return render_template('items.html', 
                             file_id=file_id,
                             parsed_data=parsed_data)
        
    except Exception as e:
        print(f"获取商品信息错误: {e}")
        flash(f'获取商品信息失败: {str(e)}', 'error')
        return redirect(url_for('upload_file'))

@app.route('/api/items/<file_id>')
def api_get_items(file_id):
    """API: 获取商品信息"""
    try:
        result_file = os.path.join(OUTPUT_FOLDER, f"{file_id}_parsed.json")
        
        if not os.path.exists(result_file):
            return jsonify({
                'success': False,
                'message': '解析数据不存在'
            }), 404
        
        with open(result_file, 'r', encoding='utf-8') as f:
            parsed_data = json.load(f)
        
        return jsonify(parsed_data)
        
    except Exception as e:
        print(f"API获取商品信息错误: {e}")
        return jsonify({
            'success': False,
            'message': f'获取失败: {str(e)}'
        }), 500

@app.route('/modify/<file_id>', methods=['POST'])
def modify_pdf(file_id):
    """修改PDF文件 - 使用新的修改策略（基于pdf_modifier.py）"""
    request_id = getattr(request, 'request_id', 'unknown')
    modification_logger = get_logger("pdf_modification")
    
    try:
        modification_logger.info(f"开始PDF修改 - 文件ID: {file_id} - 请求ID: {request_id}")
        
        # 获取修改数据
        modifications = request.json
        
        if not modifications:
            modification_logger.warning(f"没有提供修改数据 - 文件ID: {file_id} - 请求ID: {request_id}")
            return jsonify({
                'success': False,
                'message': '没有提供修改数据'
            }), 400
        
        # 记录修改参数
        items_count = len(modifications.get('items', []))
        taxes_count = len(modifications.get('taxes', []))
        has_totals = bool(modifications.get('totals'))
        
        modification_logger.info(f"修改参数 - 商品: {items_count}个, 税费: {taxes_count}个, 总计: {'有' if has_totals else '无'} - 请求ID: {request_id}",
                               extra={
                                   "file_id": file_id,
                                   "items_count": items_count,
                                   "taxes_count": taxes_count,
                                   "has_totals": has_totals,
                                   "modification_data": modifications
                               })
        
        # 查找原始文件
        upload_files = [f for f in os.listdir(UPLOAD_FOLDER) if f.startswith(file_id)]
        
        if not upload_files:
            modification_logger.error(f"原始文件不存在 - 文件ID: {file_id} - 请求ID: {request_id}")
            return jsonify({
                'success': False,
                'message': '原始文件不存在'
            }), 404
        
        input_filepath = os.path.join(UPLOAD_FOLDER, upload_files[0])
        input_file_size = os.path.getsize(input_filepath)
        
        # 生成输出文件名
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_filename = f"{file_id}_smart_modified_{timestamp}.pdf"
        output_filepath = os.path.join(OUTPUT_FOLDER, output_filename)
        
        modification_logger.info(f"准备修改PDF - 输入: {upload_files[0]} ({input_file_size} bytes), 输出: {output_filename} - 请求ID: {request_id}",
                               extra={
                                   "input_file": upload_files[0],
                                   "input_size": input_file_size,
                                   "output_file": output_filename
                               })
        
        # 若前端未带坐标，尝试从解析结果中合并 position_info
        try:
            parsed_path = os.path.join(OUTPUT_FOLDER, f"{file_id}_parsed.json")
            if os.path.exists(parsed_path):
                with open(parsed_path, 'r', encoding='utf-8') as f:
                    parsed_data = json.load(f)
                # 构建按行号的 position_info 映射
                pos_map = {}
                for it in parsed_data.get('items', []):
                    ln = str(it.get('line_no', '')).zfill(3)
                    pos_map[ln] = it.get('position_info', {})
                # 合并进前端的 modifications
                enriched_items = []
                for it in modifications.get('items', []) or []:
                    ln = str(it.get('line_no', '')).zfill(3)
                    it_pos = it.get('position_info') or pos_map.get(ln) or {}
                    enriched_items.append({
                        'line_no': ln,
                        'new_amount': it.get('new_amount', ''),
                        'position_info': it_pos
                    })
                modifications = {'items': enriched_items}
        except Exception as _:
            pass

        # 执行PDF修改（使用新策略）
        start_time = time.time()
        modifier = TaxFormModifier()
        result = modifier.modify_pdf(input_filepath, modifications, output_filepath)
        modification_duration = time.time() - start_time
        
        if result['success']:
            output_file_size = os.path.getsize(output_filepath) if os.path.exists(output_filepath) else 0
            steps_completed = result.get('steps_completed', [])
            modifications_applied = result.get('modifications_applied', [])
            calculations_updated = result.get('calculations_updated', [])
            
            modification_logger.info(f"PDF修改成功 - 文件ID: {file_id}, 输出大小: {output_file_size} bytes, 耗时: {modification_duration:.3f}s - 请求ID: {request_id}",
                                   extra={
                                       "output_size": output_file_size,
                                       "modification_duration": modification_duration,
                                       "steps_completed": len(steps_completed),
                                       "modifications_applied": len(modifications_applied),
                                       "calculations_updated": len(calculations_updated)
                                   })
            
            # 创建审计日志
            create_audit_log("pdf_modification_success", None, file_id, {
                "input_file": upload_files[0],
                "output_file": output_filename,
                "modification_type": "standard",
                "items_modified": items_count,
                "modification_duration": modification_duration,
                "steps_completed": steps_completed,
                "output_size": output_file_size
            })
            
            return jsonify({
                'success': True,
                'message': 'PDF修改成功',
                'modification_type': 'standard',
                'output_file': output_filename,
                'download_url': f'/download/{output_filename}',
                'steps_completed': steps_completed,
                'modifications_applied': modifications_applied,
                'calculations_updated': calculations_updated,
                'features': [
                    '格式检测',
                    '自动计算总额',
                    '完整处理流程',
                    '字体格式一致性保证'
                ],
                'performance': {
                    'duration': modification_duration,
                    'output_size': output_file_size
                }
            })
        else:
            error_message = result.get('message', '未知错误')
            errors = result.get('errors', [])
            
            modification_logger.error(f"PDF修改失败 - 文件ID: {file_id}, 错误: {error_message}, 耗时: {modification_duration:.3f}s - 请求ID: {request_id}",
                                    extra={
                                        "modification_duration": modification_duration,
                                        "error_message": error_message,
                                        "errors": errors
                                    })
            
            create_audit_log("pdf_modification_failed", None, file_id, {
                "input_file": upload_files[0],
                "modification_type": "standard",
                "error": error_message,
                "modification_duration": modification_duration
            })
            
            return jsonify({
                'success': False,
                'message': error_message,
                'errors': errors
            }), 500
        
    except Exception as e:
        error_msg = str(e)
        modification_logger.error(f"PDF修改异常: {error_msg} - 文件ID: {file_id} - 请求ID: {request_id}",
                                extra={
                                    "error_type": type(e).__name__,
                                    "file_id": file_id
                                },
                                exc_info=True)
        
        create_audit_log("pdf_modification_error", None, file_id, {
            "error": error_msg,
            "error_type": type(e).__name__,
            "modification_type": "smart"
        })
        
        return jsonify({
            'success': False,
            'message': f'修改失败: {error_msg}'
        }), 500

@app.route('/download/<filename>')
def download_file(filename):
    """下载修改后的PDF文件"""
    try:
        filepath = os.path.join(OUTPUT_FOLDER, filename)
        
        print(f"🔍 下载请求: {filename}")
        print(f"📁 文件路径: {filepath}")
        print(f"📋 文件是否存在: {os.path.exists(filepath)}")
        
        if not os.path.exists(filepath):
            print(f"❌ 文件不存在: {filepath}")
            return jsonify({
                'success': False,
                'message': '文件不存在'
            }), 404
        
        # 检查文件大小和类型
        file_size = os.path.getsize(filepath)
        print(f"📊 文件大小: {file_size} bytes")
        
        print(f"✅ 开始发送PDF文件: {filename}")
        return send_file(filepath, 
                        as_attachment=True, 
                        download_name=filename,
                        mimetype='application/pdf')
        
    except Exception as e:
        print(f"文件下载错误: {e}")
        return jsonify({
            'success': False,
            'message': f'下载失败: {str(e)}'
        }), 500

@app.route('/status')
def status():
    """系统状态检查"""
    try:
        # 检查各个组件
        status_info = {
            'upload_folder': os.path.exists(UPLOAD_FOLDER),
            'output_folder': os.path.exists(OUTPUT_FOLDER),
            'parser_available': True,
            'modifier_available': True,
            'timestamp': datetime.now().isoformat()
        }
        
        # 检查磁盘空间
        import shutil
        upload_space = shutil.disk_usage(UPLOAD_FOLDER)
        output_space = shutil.disk_usage(OUTPUT_FOLDER)
        
        status_info['disk_space'] = {
            'upload_free_gb': upload_space.free / (1024**3),
            'output_free_gb': output_space.free / (1024**3)
        }
        
        return jsonify({
            'success': True,
            'status': status_info
        })
        
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'状态检查失败: {str(e)}'
        }), 500

@app.errorhandler(413)
def too_large(e):
    """文件过大错误处理"""
    return jsonify({
        'success': False,
        'message': '文件过大，最大允许16MB'
    }), 413

@app.errorhandler(404)
def not_found(e):
    """404错误处理"""
    return render_template('404.html'), 404

@app.errorhandler(500)
def server_error(e):
    """500错误处理"""
    return jsonify({
        'success': False,
        'message': '服务器内部错误'
    }), 500

if __name__ == '__main__':
    # 最终系统启动日志
    app_logger.info("=== 报税单PDF处理系统启动 ===")
    app_logger.info(f"上传目录: {os.path.abspath(UPLOAD_FOLDER)}")
    app_logger.info(f"输出目录: {os.path.abspath(OUTPUT_FOLDER)}")
    app_logger.info(f"日志目录: {os.path.abspath(system_logger.log_dir)}")
    app_logger.info(f"最大文件大小: {app.config['MAX_CONTENT_LENGTH']/1024/1024}MB")
    app_logger.info("Flask应用启动中...")
    
    # 创建系统启动审计日志
    create_audit_log("system_startup", "system", "pdf_processing_app", {
        "upload_folder": os.path.abspath(UPLOAD_FOLDER),
        "output_folder": os.path.abspath(OUTPUT_FOLDER),
        "log_folder": os.path.abspath(system_logger.log_dir),
        "max_file_size_mb": app.config['MAX_CONTENT_LENGTH']/1024/1024,
        "debug_mode": True,
        "host": "0.0.0.0",
        "port": 5000
    })
    
    try:
        app.run(debug=True, host='0.0.0.0', port=5000)
    except KeyboardInterrupt:
        app_logger.info("收到中断信号，系统正常关闭")
        create_audit_log("system_shutdown", "system", "pdf_processing_app", {
            "reason": "keyboard_interrupt"
        })
    except Exception as e:
        app_logger.error(f"系统启动失败: {str(e)}", exc_info=True)
        create_audit_log("system_startup_failed", "system", "pdf_processing_app", {
            "error": str(e),
            "error_type": type(e).__name__
        })
        raise
