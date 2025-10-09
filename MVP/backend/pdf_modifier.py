#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF修改器 - 新的修改策略（基于解析器坐标的无痕替换）

核心思路：
- 前端返回被修改的商品信息（line_no、新金额等），同时后端已拥有解析器输出的每个商品的坐标信息
- 本脚本使用这些坐标，针对金额与对应税费，读取原样式（字体/字号/粗细/颜色），在原位置"无痕"覆盖为新值
"""

import fitz
import time
import logging
import os
from typing import Dict, List, Tuple, Optional

# 配置日志
def setup_logging():
    """设置日志配置，自动适应不同运行环境"""
    handlers = []
    
    # 添加控制台输出处理器
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    ))
    handlers.append(console_handler)
    
    # 尝试添加文件输出处理器
    try:
        # 确定日志文件路径
        if os.path.exists('/www/wwwroot/PDF-Modifer/MVP'):
            # 在宿主机环境
            log_dir = '/www/wwwroot/PDF-Modifer/MVP/logs'
            log_file = os.path.join(log_dir, 'pdf_modifier.log')
        else:
            # 在容器环境或其他环境
            current_dir = os.path.dirname(os.path.abspath(__file__))
            log_dir = os.path.join(current_dir, '..', 'logs')
            log_file = os.path.join(log_dir, 'pdf_modifier.log')
        
        # 确保日志目录存在
        os.makedirs(log_dir, exist_ok=True)
        
        # 添加文件处理器
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setFormatter(logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        ))
        handlers.append(file_handler)
        
        print(f"日志文件已配置: {log_file}")
        
    except Exception as e:
        print(f"无法创建日志文件，仅使用控制台输出: {e}")
    
    # 配置根日志 (兼容Python 3.6+)
    root_logger = logging.getLogger()
    # 清除现有的处理器，避免重复
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)
    
    # 设置新的处理器
    for handler in handlers:
        root_logger.addHandler(handler)
    
    root_logger.setLevel(logging.INFO)

# 执行日志配置
setup_logging()
logger = logging.getLogger(__name__)

class TaxFormModifier:
    """报税单PDF修改器 - 新策略待实现"""
    
    def __init__(self):
        """初始化修改器"""
        self.doc = None
        self.embedded_fonts = {}  # 存储每页嵌入的字体名称 {page_index: {'bold': 'F1', 'regular': 'F2'}}
    
    def modify_pdf(self, input_path: str, modifications: Dict, output_path: str) -> Dict:
        """
        修改PDF文件（新策略：坐标优先、无痕替换）
        Args:
            input_path: 输入PDF文件路径
            modifications: 修改数据
                期望格式：
                {
                  "items": [
                    {
                      "line_no": "001",
                      "new_amount": "1200",
                      "position_info": {
                        "page_num": 1,  # 可选
                        "amounts": [[x0,y0,x1,y1], ...],
                        "taxes": [ {"fee_bbox": [x0,y0,x1,y1], "rate": "7.5%"}, ... ]
                      }
                    }
                  ]
                }
            output_path: 输出PDF文件路径
        Returns:
            修改结果字典
        """
        start = time.time()
        logger.info(f"开始修改PDF文件: {input_path} -> {output_path}")
        logger.debug(f"修改数据: {modifications}")
        
        results = {
            'success': True,
            'message': 'PDF修改完成',
            'modifications_applied': [],
            'calculations_updated': [],
            'steps_completed': [],
            'errors': []
        }

        try:
            self.doc = fitz.open(input_path)
            logger.info(f"成功打开PDF文件，共{len(self.doc)}页")

            # 验证Calibri字体文件是否存在
            self._register_carlito_fonts()
            logger.info("已验证Calibri字体文件")

            items: List[Dict] = modifications.get('items', []) or []
            if not items:
                logger.warning("未提供待修改的商品列表")
                return {
                    **results,
                    'success': False,
                    'message': '未提供待修改的商品列表',
                    'errors': ['no_items']
                }

            logger.info(f"开始处理{len(items)}个商品项的修改")
            total_amount_replacements = 0
            total_tax_replacements = 0

            for i, item in enumerate(items, 1):
                line_no = str(item.get('line_no', '')).strip()
                new_amount = str(item.get('new_amount', '')).strip()
                pos = item.get('position_info', {}) or {}

                logger.info(f"处理第{i}个商品: line_no={line_no}, new_amount={new_amount}")
                logger.debug(f"商品{line_no}的位置信息: {pos}")

                if not line_no or not new_amount or not pos:
                    error_msg = f'商品{line_no or "?"}: 数据不完整，跳过'
                    logger.warning(error_msg)
                    results['errors'].append(error_msg)
                    continue

                # 金额：按坐标无痕替换（支持跨页检测）
                amt_rects = (
                    pos.get('amounts') or pos.get('amount_bboxes') or pos.get('amounts_bboxes') or pos.get('amounts_bbox') or []
                )
                page_hint = pos.get('page_num') or pos.get('page')  # 1-based 可选

                logger.info(f"商品{line_no}: 发现{len(amt_rects)}个金额坐标，页面提示: {page_hint}")
                logger.debug(f"商品{line_no}的金额坐标列表: {amt_rects}")

                # 跨页检测：分析金额坐标的页面分布
                page_groups = self._detect_page_breaks_in_amounts(amt_rects)

                amt_replaced = 0
                for j, rect_list in enumerate(amt_rects, 1):
                    if not (isinstance(rect_list, (list, tuple)) and len(rect_list) == 4):
                        logger.warning(f"商品{line_no}: 第{j}个金额坐标格式无效: {rect_list}")
                        continue
                    
                    rect = fitz.Rect(rect_list)
                    logger.debug(f"商品{line_no}: 处理第{j}个金额坐标 {rect_list}")
                    
                    # 使用跨页检测结果确定页面
                    page_index = self._get_page_for_amount_index(j-1, page_groups, page_hint)
                    if page_index is None:
                        error_msg = f'商品{line_no}: 页面选择失败，金额坐标{rect_list}跳过'
                        logger.error(error_msg)
                        results['errors'].append(error_msg)
                        continue
                    
                    logger.info(f"商品{line_no}: 选中页面{page_index + 1}进行第{j}个金额修改（跨页检测）")
                    page = self.doc[page_index]
                        
                    fmt = self._get_text_format_at_rect(page, rect)
                    logger.debug(f"商品{line_no}: 获取到的文本格式: {fmt}")
                    
                    # ⭐ 新方案：通过内容流直接替换文本，保留原字体引用
                    success = self._replace_text_in_content_stream(page, rect, new_amount, fmt)
                    
                    if not success:
                        # 回退到传统方案：清除+重写
                        logger.warning(f"商品{line_no}: 内容流替换失败，使用传统清除+重写方案")
                        
                        # 使用原始span的精确bbox进行清除
                        obb = fmt.get('original_bbox')
                        if obb and len(obb) >= 4:
                            margin_x = 1.0
                            margin_y = 1.0
                            clear_rect = fitz.Rect(
                                obb[0] + margin_x, 
                                obb[1] + margin_y, 
                                obb[2] - margin_x, 
                                obb[3] - margin_y
                            )
                            logger.debug(f"商品{line_no}: 使用收缩后的span bbox清除: {clear_rect}")
                        else:
                            clear_rect = self._create_safe_rect(rect, margin=1.0)
                            logger.debug(f"商品{line_no}: 回退使用收缩后的传入rect清除: {clear_rect}")
                        
                        page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                        page.apply_redactions()
                        
                        # 写入新文本
                        success = self._try_write_with_original_font(page, rect, new_amount, fmt)
                        if not success:
                            self._write_text_with_format(page, rect, new_amount, fmt)
                    amt_replaced += 1
                    logger.info(f"商品{line_no}: 成功替换金额为 '{new_amount}' 在坐标 {rect_list}")
                    results['modifications_applied'].append({
                        'type': 'amount', 
                        'line_no': line_no, 
                        'page': page_index + 1, 
                        'rect': rect_list,
                        'original_is_bold': bool(fmt.get('flags', 0) & 16)  # 保存原始粗体属性
                    })

                total_amount_replacements += amt_replaced
                logger.info(f"商品{line_no}: 完成{amt_replaced}个金额的替换")

                # 税费：若提供税费坐标与税率，则据新金额重算并替换（支持跨页检测）
                tax_items = pos.get('taxes') or pos.get('taxes_list') or []
                logger.info(f"商品{line_no}: 发现{len(tax_items)}个税费项")
                logger.debug(f"商品{line_no}的税费项列表: {tax_items}")
                
                # 税费跨页检测：分析税费坐标的页面分布
                tax_page_groups = self._detect_page_breaks_in_taxes(tax_items)
                
                tax_replaced = 0
                try:
                    amount_val = float(new_amount.replace(',', ''))
                    logger.debug(f"商品{line_no}: 解析的金额值: {amount_val}")
                except Exception as e:
                    amount_val = None
                    logger.warning(f"商品{line_no}: 无法解析金额 '{new_amount}': {e}")

                for k, tx in enumerate(tax_items, 1):
                    fee_bbox = tx.get('fee_bbox') or tx.get('bbox')
                    rate_raw = tx.get('rate')
                    logger.debug(f"商品{line_no}: 处理第{k}个税费项, bbox={fee_bbox}, rate={rate_raw}")
                    
                    if not fee_bbox or amount_val is None:
                        logger.warning(f"商品{line_no}: 第{k}个税费项缺少必要信息，跳过")
                        continue
                    if not (isinstance(fee_bbox, (list, tuple)) and len(fee_bbox) == 4):
                        logger.warning(f"商品{line_no}: 第{k}个税费坐标格式无效: {fee_bbox}")
                        continue
                    
                    rect = fitz.Rect(fee_bbox)
                    # 使用跨页检测结果确定税费页面
                    page_index = self._get_page_for_amount_index(k-1, tax_page_groups, page_hint)
                    if page_index is None:
                        logger.warning(f"商品{line_no}: 第{k}个税费项页面选择失败")
                        continue
                    
                    logger.info(f"商品{line_no}: 选中页面{page_index + 1}进行第{k}个税费修改（跨页检测）")
                    page = self.doc[page_index]

                    # 解析税率
                    rate_val = self._parse_rate(rate_raw)
                    if rate_val is None:
                        logger.warning(f"商品{line_no}: 第{k}个税费项税率解析失败: {rate_raw}")
                        continue
                    
                    new_fee = f"{amount_val * rate_val:.2f}"
                    logger.info(f"商品{line_no}: 计算新税费: {amount_val} × {rate_val} = {new_fee}")

                    fmt = self._get_text_format_at_rect(page, rect)
                    logger.debug(f"商品{line_no}: 第{k}个税费项文本格式: {fmt}")
                    
                    # ⭐ 新方案：通过内容流直接替换文本，保留原字体引用
                    success = self._replace_text_in_content_stream(page, rect, new_fee, fmt)
                    
                    if not success:
                        # 回退到传统方案：清除+重写
                        logger.warning(f"商品{line_no}: 第{k}个税费内容流替换失败，使用传统方案")
                        
                        # 税费同样使用收缩后的bbox进行清除
                        obb = fmt.get('original_bbox')
                        if obb and len(obb) >= 4:
                            margin_x = 1.0
                            margin_y = 1.0
                            clear_rect = fitz.Rect(
                                obb[0] + margin_x, 
                                obb[1] + margin_y, 
                                obb[2] - margin_x, 
                                obb[3] - margin_y
                            )
                            logger.debug(f"商品{line_no}: 第{k}个税费使用收缩后的span bbox清除: {clear_rect}")
                        else:
                            clear_rect = self._create_safe_rect(rect, margin=1.0)
                            logger.debug(f"商品{line_no}: 第{k}个税费回退使用收缩后的传入rect清除: {clear_rect}")
                        
                        page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                        page.apply_redactions()
                        
                    # 写入税费（使用简单模式，不用fill_textbox）
                    success = self._write_text_simple(page, rect, new_fee, fmt)
                    if not success:
                        logger.warning("税费简单写入失败，使用标准方法")
                        success = self._try_write_with_original_font(page, rect, new_fee, fmt)
                        if not success:
                            self._write_text_with_format(page, rect, new_fee, fmt)
                    tax_replaced += 1
                    logger.info(f"商品{line_no}: 成功替换第{k}个税费为 '{new_fee}' 在坐标 {fee_bbox}")
                    results['modifications_applied'].append({
                        'type': 'tax', 
                        'line_no': line_no, 
                        'page': page_index + 1, 
                        'rect': fee_bbox, 
                        'rate': rate_raw,
                        'original_is_bold': bool(fmt.get('flags', 0) & 16)  # 保存原始粗体属性
                    })

                total_tax_replacements += tax_replaced
                logger.info(f"商品{line_no}: 完成{tax_replaced}个税费的替换")

            # 处理Total Entered Value总金额（自动计算所有商品金额之和）
            logger.info("开始计算并更新Total Entered Value总金额")
            
            # 计算所有商品的new_amount之和
            total_amount = 0.0
            for item in items:
                try:
                    new_amount = str(item.get('new_amount', '')).strip()
                    if new_amount:
                        amount_val = float(new_amount.replace(',', ''))
                        total_amount += amount_val
                        logger.debug(f"商品{item.get('line_no')}: 金额{amount_val} (累计: {total_amount})")
                except Exception as e:
                    logger.warning(f"解析商品{item.get('line_no')}金额失败: {e}")
            
            logger.info(f"计算的Total Entered Value: {total_amount:.2f}")
            
            if total_amount > 0:
                # 获取Total Entered Value的位置信息（如果前端提供）
                total_value_info = modifications.get('total_entered_value') or modifications.get('total_value') or {}
                pos_info = total_value_info.get('position_info', {}) if isinstance(total_value_info, dict) else {}
                
                total_result = self._update_total_entered_value(total_amount, pos_info)
                if total_result['success']:
                    logger.info(f"✓ Total Entered Value更新成功: {total_result['message']}")
                    results['modifications_applied'].extend(total_result.get('modifications', []))
                    results['steps_completed'].append('total_entered_value_updated')
                else:
                    logger.warning(f"Total Entered Value更新失败: {total_result['message']}")
                    results['errors'].append(total_result.get('error', 'total_value_update_failed'))
            else:
                logger.warning("计算的总金额为0，跳过Total Entered Value更新")

            # 位置调整：差异化边距设置 - 金额3.5px，税费0px，支持智能二次修正
            logger.info("开始进行位置调整，差异化边距设置: 金额3.5px, 税费0px (使用TextWriter API)")
            alignment_results = self._adjust_text_alignment(results['modifications_applied'])
            if alignment_results['success']:
                logger.info(f"位置调整完成：调整了{alignment_results['adjusted_count']}个文本位置")
                results['steps_completed'].append('position_alignment')
            else:
                logger.warning(f"位置调整部分失败：{alignment_results['message']}")

            # 保存（使用压缩和优化选项）
            logger.info(f"开始保存修改后的PDF到: {output_path}")
            self.doc.save(
                output_path,
                garbage=4,           # 最高级别的垃圾回收，移除未使用的对象
                deflate=True,        # 启用deflate压缩
                clean=True,          # 清理和优化PDF结构
                pretty=False         # 不美化输出，减小文件大小
            )
            self.doc.close()
            logger.info("PDF文件保存并关闭成功（已启用压缩优化）")

            duration = time.time() - start
            results['steps_completed'].append('coordinate_based_replace')
            results['calculations_updated'].append({'taxes_recomputed_for_items': True})
            final_message = f"PDF修改完成：金额{total_amount_replacements}处，税费{total_tax_replacements}处，用时{duration:.3f}s"
            results['message'] = final_message
            results['success'] = True
            
            logger.info(final_message)
            return results

        except Exception as e:
            logger.error(f"PDF修改过程中发生错误: {e}", exc_info=True)
            try:
                if self.doc:
                    self.doc.close()
                    logger.info("已关闭PDF文档")
            except Exception as close_e:
                logger.error(f"关闭PDF文档时发生错误: {close_e}")
            
            error_result = {
                'success': False,
                'message': f'PDF修改失败: {e}',
                'modifications_applied': [],
                'calculations_updated': [],
                'steps_completed': [],
                'errors': [str(e)]
            }
            logger.error(f"返回错误结果: {error_result}")
            return error_result

    # =============== 内部工具函数 ===============

    def _update_total_entered_value(self, total_amount: float, pos_info: Dict = None) -> Dict:
        """
        更新Total Entered Value总金额
        Args:
            total_amount: 计算好的总金额（所有商品金额之和）
            pos_info: 位置信息（可选）{
                "page_num": 1,
                "bbox": [x0, y0, x1, y1]
            }
        """
        try:
            if pos_info is None:
                pos_info = {}
            
            # 格式化总金额（保留2位小数）
            new_value = f"{total_amount:.2f}"
            
            logger.info(f"开始更新Total Entered Value为: {new_value}")
            
            # 如果提供了bbox，直接使用
            bbox = pos_info.get('bbox')
            page_hint = pos_info.get('page_num') or pos_info.get('page')
            
            if bbox and len(bbox) == 4:
                # 直接使用提供的坐标
                logger.info(f"使用提供的坐标: {bbox}")
                page_index = (page_hint - 1) if page_hint else 0
                if page_index < 0 or page_index >= len(self.doc):
                    page_index = 0
                
                page = self.doc[page_index]
                rect = fitz.Rect(bbox)
                
                # 获取原文本格式
                fmt = self._get_text_format_at_rect(page, rect)
                original_text = fmt.get('original_text', '').strip()
                
                # 清除原文本
                clear_rect = self._create_safe_rect(rect, margin=1.0)
                page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                page.apply_redactions()
                
                # 使用TextWriter写入新值
                success = self._try_write_with_original_font(page, rect, new_value, fmt)
                if not success:
                    self._write_text_with_format(page, rect, new_value, fmt)
                
                logger.info(f"✓ Total Entered Value已更新: '{original_text}' -> '{new_value}'")
                
                return {
                    'success': True,
                    'message': f'已更新为{new_value}',
                    'modifications': [{
                        'type': 'total_value',
                        'page': page_index + 1,
                        'rect': bbox,
                        'old_value': original_text,
                        'new_value': new_value,
                        'original_is_bold': bool(fmt.get('flags', 0) & 16)
                    }]
                }
            else:
                # 通过精确范围定位总金额
                logger.info("未提供坐标，使用精确范围搜索Total Entered Value")
                
                for page_num in range(len(self.doc)):
                    page = self.doc[page_num]
                    
                    # ⭐ 使用精确的搜索范围（基于实际PDF结构）
                    # 通常Total Entered Value在页面底部固定位置
                    search_area = fitz.Rect(193.0, 547.3140869140625, 224.46307373046875, 568.094970703125)
                    
                    logger.info(f"在第{page_num+1}页使用精确范围搜索总金额: {search_area}")
                    
                    # 获取搜索区域内的文本
                    text_dict = page.get_text("dict", clip=search_area)
                    
                    # 查找数字文本（总金额）
                    for blk in text_dict.get('blocks', []):
                        for ln in blk.get('lines', []):
                            for sp in ln.get('spans', []):
                                text = sp.get('text', '').strip()
                                # 判断是否为金额（数字，可能包含逗号和小数点）
                                if text and text.replace(',', '').replace('.', '').replace(' ', '').isdigit():
                                    amount_bbox = sp.get('bbox')
                                    logger.info(f"✓ 在精确范围内找到总金额: '{text}' 在坐标 {amount_bbox}")
                                    
                                    # 替换总金额
                                    amount_rect = fitz.Rect(amount_bbox)
                                    fmt = self._get_text_format_at_rect(page, amount_rect)
                                    
                                    # 清除原文本
                                    clear_rect = self._create_safe_rect(amount_rect, margin=1.0)
                                    page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                                    page.apply_redactions()
                                    
                                    # 写入新值（使用原位置，不做偏移调整）
                                    success = self._try_write_with_original_font(page, amount_rect, new_value, fmt)
                                    if not success:
                                        self._write_text_with_format(page, amount_rect, new_value, fmt)
                                    
                                    logger.info(f"✓ Total Entered Value已更新: '{text}' -> '{new_value}'")
                                    
                                    return {
                                        'success': True,
                                        'message': f'已更新为{new_value}',
                                        'modifications': [{
                                            'type': 'total_value',
                                            'page': page_num + 1,
                                            'rect': amount_bbox,
                                            'old_value': text,
                                            'new_value': new_value,
                                            'original_is_bold': bool(fmt.get('flags', 0) & 16),
                                            'skip_alignment': True  # ⭐ 标记为跳过位置调整
                                        }]
                                    }
                
                return {'success': False, 'error': '未找到Total Entered Value'}
                
        except Exception as e:
            logger.error(f"更新Total Entered Value失败: {e}", exc_info=True)
            return {'success': False, 'error': str(e)}

    def _replace_text_in_content_stream(self, page: fitz.Page, rect: fitz.Rect, new_text: str, fmt: Dict) -> bool:
        """
        通过直接修改PDF内容流来替换文本，保留原字体引用
        这样可以保持原始字体的所有属性（包括粗体标志）
        """
        try:
            import re
            
            # 获取原始文本
            original_text = fmt.get('original_text', '').strip()
            if not original_text:
                logger.warning("无法获取原始文本，跳过内容流替换")
                return False
            
            logger.info(f"尝试内容流替换: '{original_text}' -> '{new_text}'")
            
            # 获取页面的内容流
            try:
                # 读取内容流
                cont = page.read_contents()
                if not cont:
                    logger.warning("无法读取页面内容流")
                    return False
                
                content_stream = cont.decode('latin-1', errors='ignore')
                logger.debug(f"内容流长度: {len(content_stream)} 字节")
                
                # 将文本转换为十六进制编码（PDF常用格式）
                def text_to_hex(text):
                    """将文本转换为PDF十六进制格式 <XXXX>"""
                    return ''.join([f'{ord(c):02X}' for c in text])
                
                original_hex = text_to_hex(original_text)
                new_hex = text_to_hex(new_text)
                
                logger.debug(f"原始文本十六进制: <{original_hex}>")
                logger.debug(f"新文本十六进制: <{new_hex}>")
                
                # PDF文本可能以多种方式编码，按优先级尝试
                replacements = [
                    # 格式1: 十六进制编码 <XXXX>
                    (f'<{original_hex}>', f'<{new_hex}>'),
                    # 格式2: 带空格的十六进制（去除空格后的文本）
                    (f'<{text_to_hex(original_text.replace(" ", ""))}>', f'<{new_hex}>'),
                    # 格式3: 直接文本 (text)
                    (f'({original_text})', f'({new_text})'),
                    # 格式4: 数组格式 [(text)]
                    (f'[({original_text})]', f'[({new_text})]'),
                    # 格式5: 带前导空格 (       text)
                    (f'(        {original_text})', f'(        {new_text})'),
                    (f'( {original_text})', f'( {new_text})'),
                ]
                
                modified = False
                new_content = content_stream
                
                for old_pattern, new_pattern in replacements:
                    if old_pattern in new_content:
                        # 只替换第一个匹配项（避免影响其他位置的相同文本）
                        new_content = new_content.replace(old_pattern, new_pattern, 1)
                        modified = True
                        logger.info(f"✓ 成功在内容流中替换: {old_pattern[:30]}... -> {new_pattern[:30]}...")
                        break
                
                if not modified:
                    # 调试：输出内容流中可能包含原始文本的片段
                    if original_text in content_stream:
                        logger.warning(f"文本'{original_text}'在内容流中存在，但格式不匹配")
                        # 查找包含该文本的上下文
                        pos = content_stream.find(original_text)
                        if pos >= 0:
                            context = content_stream[max(0, pos-50):min(len(content_stream), pos+50)]
                            logger.debug(f"文本上下文: ...{context}...")
                    else:
                        logger.warning(f"在内容流中完全未找到文本 '{original_text}'")
                    return False
                
                # 将修改后的内容写回
                new_cont_bytes = new_content.encode('latin-1', errors='ignore')
                page.set_contents(new_cont_bytes)
                
                logger.info(f"✓ 内容流替换成功，保留了原始字体引用")
                return True
                
            except Exception as e:
                logger.error(f"内容流操作失败: {e}", exc_info=True)
                return False
                
        except Exception as e:
            logger.error(f"内容流替换过程出错: {e}", exc_info=True)
            return False

    def _register_carlito_fonts(self):
        """提前将Calibri字体嵌入到PDF（优化：只使用粗体，全文档共享）"""
        try:
            # ⭐ 只使用Calibri粗体（calibrib.ttf），不使用常规字体
            bold_path = "/app/fonts/calibrib.ttf"     # Calibri Bold
            
            # 检查bold字体是否存在
            bold_exists = os.path.exists(bold_path)
            if not bold_exists:
                logger.error(f"✗ Calibri-Bold不存在: {bold_path}")
                # 尝试使用Carlito作为后备
                bold_path = "/app/fonts/Carlito-Bold.ttf"
                if os.path.exists(bold_path):
                    logger.warning(f"⚠ 回退使用Carlito-Bold: {bold_path}")
                    bold_exists = True
                else:
                    logger.error(f"✗ 所有粗体字体都不存在")
                    return
            
            logger.info(f"✓ 开始将Calibri-Bold字体嵌入到PDF（优化模式：全文档共享）")
            
            # ⭐ 优化：只在第一页嵌入字体，然后全文档共享
            # 这样可以大幅减小文件大小，避免重复嵌入
            if len(self.doc) > 0 and bold_exists:
                first_page = self.doc[0]
                
                # 在第一页嵌入粗体字体
                try:
                    bold_xref = first_page.insert_font(fontfile=bold_path)
                    logger.info(f"✓ 已嵌入Calibri-Bold字体 (xref: {bold_xref})")
                except Exception as e:
                    logger.warning(f"Calibri-Bold嵌入失败: {e}")
            
            # ⚠️ 关键：所有页面的bold和regular都使用同一个粗体字体
            # 因为不需要常规字体，统一使用粗体
            for page_num in range(len(self.doc)):
                self.embedded_fonts[page_num] = {
                    'bold': bold_path,
                    'regular': bold_path  # regular也使用粗体
                }
            
            logger.info(f"✓ 字体配置完成，已为{len(self.doc)}个页面配置Calibri-Bold字体")
            logger.info(f"   使用字体: {bold_path} (bold和regular统一使用此字体)")
                    
        except Exception as e:
            logger.error(f"嵌入Calibri字体失败: {e}")
            # 即使失败，也要设置默认路径避免后续错误
            fallback_path = "/app/fonts/Carlito-Bold.ttf"
            for page_num in range(len(self.doc)):
                self.embedded_fonts[page_num] = {
                    'bold': fallback_path,
                    'regular': fallback_path
                }

    def _detect_page_breaks_in_amounts(self, amounts: List[List[float]]) -> Dict[int, List[int]]:
        """
        检测金额坐标列表中的跨页情况，返回页面分组
        
        Args:
            amounts: 金额坐标列表 [[x0,y0,x1,y1], ...]
            
        Returns:
            Dict[page_index, List[amount_indices]] 页面索引到金额索引列表的映射
        """
        if not amounts:
            return {}
            
        logger.debug(f"开始检测{len(amounts)}个金额坐标的跨页情况")
        
        # 提取所有Y坐标（使用y0作为参考点）
        y_coords = []
        for i, amt_rect in enumerate(amounts):
            if isinstance(amt_rect, (list, tuple)) and len(amt_rect) >= 4:
                y_coords.append((i, amt_rect[1]))  # (索引, y0坐标)
        
        if not y_coords:
            return {}
            
        logger.debug(f"Y坐标序列: {[f'{i}:{y:.1f}' for i, y in y_coords]}")
        
        # 检测跨页跳跃：Y坐标大幅下降（跨页阈值：下降超过100px）
        PAGE_BREAK_THRESHOLD = 100.0
        page_groups = {0: []}  # 页面0（第一页）开始
        current_page = 0
        
        prev_y = y_coords[0][1] if y_coords else 0
        
        for i, (amt_index, y) in enumerate(y_coords):
            if i > 0:  # 从第二个坐标开始检测
                y_diff = prev_y - y  # 计算Y坐标下降幅度
                logger.debug(f"金额{amt_index}: Y={y:.1f}, 与前一个的差值={y_diff:+.1f}px")
                
                if y_diff > PAGE_BREAK_THRESHOLD:
                    # 检测到跨页：Y坐标大幅下降
                    current_page += 1
                    page_groups[current_page] = []
                    logger.info(f"检测到跨页：金额{amt_index}从Y={prev_y:.1f}跳到Y={y:.1f}，分配到页面{current_page + 1}")
            
            page_groups[current_page].append(amt_index)
            prev_y = y
        
        logger.info(f"跨页检测完成，分组结果: {dict((k+1, v) for k, v in page_groups.items())}")
        return page_groups

    def _detect_page_breaks_in_taxes(self, tax_items: List[Dict]) -> Dict[int, List[int]]:
        """
        检测税费坐标列表中的跨页情况，返回页面分组
        
        Args:
            tax_items: 税费项列表 [{"fee_bbox": [x0,y0,x1,y1], "rate": "7.5%"}, ...]
            
        Returns:
            Dict[page_index, List[tax_indices]] 页面索引到税费索引列表的映射
        """
        if not tax_items:
            return {}
            
        logger.debug(f"开始检测{len(tax_items)}个税费坐标的跨页情况")
        
        # 提取所有税费的Y坐标
        y_coords = []
        for i, tax_item in enumerate(tax_items):
            fee_bbox = tax_item.get('fee_bbox') or tax_item.get('bbox')
            if isinstance(fee_bbox, (list, tuple)) and len(fee_bbox) >= 4:
                y_coords.append((i, fee_bbox[1]))  # (索引, y0坐标)
        
        if not y_coords:
            return {}
            
        logger.debug(f"税费Y坐标序列: {[f'{i}:{y:.1f}' for i, y in y_coords]}")
        
        # 检测跨页跳跃：Y坐标大幅下降（跨页阈值：下降超过100px）
        PAGE_BREAK_THRESHOLD = 100.0
        page_groups = {0: []}  # 页面0（第一页）开始
        current_page = 0
        
        prev_y = y_coords[0][1] if y_coords else 0
        
        for i, (tax_index, y) in enumerate(y_coords):
            if i > 0:  # 从第二个坐标开始检测
                y_diff = prev_y - y  # 计算Y坐标下降幅度
                logger.debug(f"税费{tax_index}: Y={y:.1f}, 与前一个的差值={y_diff:+.1f}px")
                
                if y_diff > PAGE_BREAK_THRESHOLD:
                    # 检测到跨页：Y坐标大幅下降
                    current_page += 1
                    page_groups[current_page] = []
                    logger.info(f"检测到税费跨页：税费{tax_index}从Y={prev_y:.1f}跳到Y={y:.1f}，分配到页面{current_page + 1}")
            
            page_groups[current_page].append(tax_index)
            prev_y = y
        
        logger.info(f"税费跨页检测完成，分组结果: {dict((k+1, v) for k, v in page_groups.items())}")
        return page_groups

    def _get_page_for_amount_index(self, amount_index: int, page_groups: Dict[int, List[int]], page_hint: Optional[int]) -> Optional[int]:
        """
        根据金额索引和跨页检测结果确定页面
        
        Args:
            amount_index: 金额在列表中的索引（0-based）
            page_groups: 跨页检测结果 {page_index: [amount_indices]}
            page_hint: 页面提示（1-based，可选）
            
        Returns:
            页面索引（0-based）或None
        """
        logger.debug(f"为金额索引{amount_index}确定页面，分组: {page_groups}")
        
        # 在分组中查找该金额索引所属的页面
        for page_offset, amount_indices in page_groups.items():
            if amount_index in amount_indices:
                # 计算实际页面索引：基础页面 + 页面偏移
                base_page = (page_hint - 1) if isinstance(page_hint, int) and page_hint >= 1 else 0
                actual_page_index = base_page + page_offset
                
                logger.info(f"金额索引{amount_index}分配到页面{actual_page_index + 1} (基础页面{base_page + 1} + 偏移{page_offset})")
                
                # 验证页面索引有效性
                if 0 <= actual_page_index < len(self.doc):
                    return actual_page_index
                else:
                    logger.error(f"计算出的页面索引{actual_page_index}超出文档范围[0,{len(self.doc)-1}]")
                    return None
        
        # 如果没有在分组中找到，回退到原始页面选择逻辑
        logger.warning(f"金额索引{amount_index}未在分组中找到，回退到页面提示")
        if isinstance(page_hint, int) and 1 <= page_hint <= len(self.doc):
            return page_hint - 1
        else:
            return 0 if len(self.doc) > 0 else None

    def _select_page_for_rect(self, rect: fitz.Rect, page_hint: Optional[int]) -> Optional[int]:
        """根据提示页或自动探测文本，选择矩形所在页的索引（0-based）。"""
        logger.debug(f"选择页面: rect={rect}, page_hint={page_hint}")
        
        # 优先提示页（1-based→0-based）
        if isinstance(page_hint, int) and 1 <= page_hint <= len(self.doc):
            selected_page = page_hint - 1
            logger.debug(f"使用提示页面: {page_hint} -> 索引{selected_page}")
            return selected_page
        
        # 自动检测：找到第一个在该rect内有文本的页面
        logger.debug("开始自动检测页面...")
        for i in range(len(self.doc)):
            try:
                td = self.doc[i].get_text("dict", clip=rect)
                if td and 'blocks' in td:
                    for blk in td['blocks']:
                        for ln in blk.get('lines', []):
                            if ln.get('spans'):
                                logger.debug(f"在页面{i + 1}找到文本，选择此页面")
                                return i
            except Exception as e:
                logger.debug(f"检测页面{i + 1}时出错: {e}")
                pass
        
        # 回退：第一页
        fallback_page = 0 if len(self.doc) > 0 else None
        logger.warning(f"未能自动检测到合适页面，回退到第一页: {fallback_page}")
        return fallback_page

    def _get_text_format_at_rect(self, page: fitz.Page, rect: fitz.Rect) -> Dict:
        """获取矩形区域内首个文本的格式信息和位置信息；找不到则返回默认。"""
        logger.debug(f"获取文本格式: rect={rect}")
        
        try:
            td = page.get_text("dict", clip=rect)
            if td and 'blocks' in td:
                logger.debug(f"找到{len(td.get('blocks', []))}个文本块")
                for blk_idx, blk in enumerate(td['blocks']):
                    for ln_idx, ln in enumerate(blk.get('lines', [])):
                        for sp_idx, sp in enumerate(ln.get('spans', [])):
                            # 获取原始文本的精确位置信息
                            span_bbox = sp.get('bbox', rect)
                            span_text = sp.get('text', '')
                            # 提取完整的字体格式信息
                            format_info = {
                                'fontname': sp.get('font', 'helv'),
                                'fontsize': float(sp.get('size', 8.0)),
                                'flags': int(sp.get('flags', 0)),
                                'color': sp.get('color', 0),
                                'original_bbox': span_bbox,
                                'baseline_y': span_bbox[3],  # span bbox的bottom即为baseline
                                'left_x': span_bbox[0],      # span bbox的left即为文本左边界
                                'original_text': span_text,  # 原始文本内容
                                'char_count': len(span_text.strip()) if span_text else 0
                            }
                            
                            # 解析字体样式标志
                            is_bold = bool(format_info['flags'] & 16)
                            is_italic = bool(format_info['flags'] & 2)
                            style_desc = []
                            if is_bold:
                                style_desc.append("粗体")
                            if is_italic:
                                style_desc.append("斜体")
                            style_str = "+".join(style_desc) if style_desc else "常规"
                            
                            logger.info(f"找到原始文本: '{span_text}' | 字体: {format_info['fontname']} | 大小: {format_info['fontsize']}pt | 样式: {style_str} | 颜色: {format_info['color']}")
                            logger.debug(f"详细格式信息: {format_info}")
                            return format_info
        except Exception as e:
            logger.debug(f"获取文本格式时出错: {e}")
            pass
        
        default_format = {
            'fontname': 'helv',
            'fontsize': 8.0,
            'flags': 0,
            'color': 0,
            'original_bbox': [rect.x0, rect.y0, rect.x1, rect.y1],
            'baseline_y': rect.y1,
            'left_x': rect.x0
        }
        logger.debug(f"使用默认格式: {default_format}")
        return default_format

    def _create_safe_rect(self, rect: fitz.Rect, margin: float = 2.0) -> fitz.Rect:
        """在原矩形基础上收缩边距，避免影响相邻字符。"""
        safe_rect = fitz.Rect(rect.x0 + margin, rect.y0 + margin, rect.x1 - margin, rect.y1 - margin)
        
        # 确保收缩后的矩形仍然有效（宽度和高度大于0）
        if safe_rect.width <= 0 or safe_rect.height <= 0:
            logger.warning(f"收缩边距过大，回退使用原始矩形: {rect}")
            return rect
        
        return safe_rect

    def _calculate_compact_text_width(self, text: str, fontsize: float, fontname: str, flags: int, is_bold: bool) -> float:
        """计算紧凑的文本宽度，专用于精确右对齐"""
        clean_text = text.strip()
        
        # 优先使用精确测量方法，支持Times-Bold等常用字体
        precise_width = self._measure_text_width_precisely(clean_text, fontsize, fontname, flags, is_bold)
        if precise_width is not None:
            logger.debug(f"精确测量文本宽度: '{clean_text}' = {precise_width:.2f}px ({fontname})")
            return precise_width
        
        base_width = self._estimate_text_width_by_fontname(clean_text, fontsize, fontname, flags)
        
        # 对数字文本进行紧凑调整（去除字符间额外间距）
        if clean_text.replace('.', '').replace(',', '').isdigit():
            # 数字文本紧凑调整：基于字符数量的精确计算
            char_count = len(clean_text)
            if char_count <= 4:  # 如"1500"
                # 短数字使用更紧凑的系数
                compact_width = base_width * 0.90  # 减少10%的间距
            else:
                # 长数字使用标准紧凑
                compact_width = base_width * 0.95  # 减少5%的间距
            
            logger.debug(f"数字文本紧凑调整({char_count}位): '{clean_text}' {base_width:.2f}px -> {compact_width:.2f}px")
            return compact_width
        
        return base_width

    def _measure_text_width_precisely(self, text: str, fontsize: float, fontname: str, flags: int, is_bold: bool) -> Optional[float]:
        """精确测量文本宽度，支持多种字体"""
        clean_text = text.strip()
        
        # 获取合适的字体候选
        font_candidates = self._get_font_candidates(fontname, flags)
        
        for font_candidate in font_candidates[:3]:  # 尝试前3个最佳候选
            try:
                # 使用临时页面测量实际渲染宽度
                temp_doc = fitz.open()
                temp_page = temp_doc.new_page()
                
                # 在固定位置插入文本
                insert_point = fitz.Point(100, 100)
                
                # 如果是Calibri字体，尝试使用Calibri字体文件
                if 'calibri' in fontname.lower():
                    fontfile_path = self._resolve_carlito_font_path(is_bold)
                    if fontfile_path and os.path.exists(fontfile_path):
                        temp_page.insert_text(insert_point, clean_text, fontsize=fontsize, fontfile=fontfile_path)
                    else:
                        temp_page.insert_text(insert_point, clean_text, fontsize=fontsize, fontname=font_candidate)
                else:
                    # 使用系统字体
                    temp_page.insert_text(insert_point, clean_text, fontsize=fontsize, fontname=font_candidate)
                
                # 搜索刚插入的文本获取精确边界
                search_rect = fitz.Rect(90, 80, 300, 120)
                found = temp_page.search_for(clean_text, clip=search_rect)
                
                if found:
                    actual_bbox = found[0]
                    # 计算实际文本宽度，不包含字符间距
                    actual_width = actual_bbox.x1 - actual_bbox.x0
                    temp_doc.close()
                    logger.debug(f"成功精确测量: '{clean_text}' 使用字体 '{font_candidate}' = {actual_width:.2f}px")
                    return actual_width
                
                temp_doc.close()
                logger.debug(f"字体 '{font_candidate}' 测量失败，尝试下一个")
                    
            except Exception as e:
                logger.debug(f"字体 '{font_candidate}' 精确测量失败: {e}")
                continue
        
        logger.debug(f"所有字体候选都无法精确测量，回退到估算")
        return None

    def _adjust_text_alignment(self, modifications_applied: List[Dict]) -> Dict:
        """调整所有修改过的文本位置，金额右对齐到3.5px，税费右对齐到0px"""
        try:
            adjusted_count = 0
            failed_count = 0
            
            # 差异化边距设置
            margin_settings = {
                'amount': 3.5,  # 金额边距
                'tax': 0        # 税费边距
            }
            
            logger.info(f"开始调整{len(modifications_applied)}个文本位置，差异化边距: 金额{margin_settings['amount']}px, 税费{margin_settings['tax']}px")
            
            for mod in modifications_applied:
                try:
                    mod_type = mod.get('type', 'unknown')
                    page_num = mod.get('page', 1)
                    rect_list = mod.get('rect', [])
                    line_no = mod.get('line_no', 'unknown')
                    original_is_bold = mod.get('original_is_bold', True)  # 获取原始粗体属性，默认True
                    skip_alignment = mod.get('skip_alignment', False)  # 是否跳过位置调整
                    
                    # ⭐ 跳过total_value类型的位置调整（保持原位置）
                    if skip_alignment or mod_type == 'total_value':
                        logger.info(f"跳过{mod_type} {line_no}的位置调整（保持原位置）")
                        continue
                    
                    # 根据类型选择目标边距
                    target_margin = margin_settings.get(mod_type, 1.8)  # 默认1.8px
                    
                    if not rect_list or len(rect_list) != 4:
                        logger.warning(f"跳过无效坐标: {mod}")
                        failed_count += 1
                        continue
                    
                    page_index = page_num - 1  # 转为0-based
                    if page_index < 0 or page_index >= len(self.doc):
                        logger.warning(f"页面索引超出范围: {page_num}")
                        failed_count += 1
                        continue
                    
                    page = self.doc[page_index]
                    rect = fitz.Rect(rect_list)
                    
                    logger.debug(f"调整{mod_type} {line_no} 在页面{page_num}, 坐标{rect_list}, 目标边距{target_margin}px, 原始粗体={original_is_bold}")
                    
                    # 获取当前位置的文本和格式
                    current_fmt = self._get_text_format_at_rect(page, rect)
                    current_text = current_fmt.get('original_text', '').strip()
                    
                    # ⭐ 强制使用原始的粗体属性，不依赖重新读取的格式
                    current_fmt['flags'] = 16 if original_is_bold else 0
                    logger.debug(f"强制设置粗体标志: {original_is_bold} (flags={current_fmt['flags']})")
                    
                    if not current_text:
                        logger.warning(f"未找到{mod_type} {line_no}的当前文本，跳过")
                        failed_count += 1
                        continue
                    
                    logger.debug(f"找到当前文本: '{current_text}'")
                    
                    # 右对齐调整（传递原始粗体属性）
                    result = self._realign_text_to_margin(page, rect, current_text, current_fmt, target_margin, mod_type, line_no, original_is_bold)
                    if result['success']:
                        adjusted_count += 1
                        # 更新坐标记录
                        mod['adjusted_rect'] = result['new_rect']
                        mod['adjusted_position'] = result['new_position']
                        logger.info(f"成功调整{mod_type} {line_no}: '{current_text}' 到{target_margin}px边距")
                    else:
                        failed_count += 1
                        logger.warning(f"{mod_type} {line_no}位置调整失败")
                        
                except Exception as e:
                    logger.error(f"调整文本位置时出错: {e}")
                    failed_count += 1
            
            # 统计不同类型的调整情况
            type_stats = {}
            for mod in modifications_applied:
                mod_type = mod.get('type', 'unknown')
                if mod_type not in type_stats:
                    type_stats[mod_type] = 0
                if mod.get('adjusted_rect'):  # 如果有调整记录
                    type_stats[mod_type] += 1
            
            stats_message = ", ".join([f"{t}: {c}个" for t, c in type_stats.items()])
            
            return {
                'success': failed_count == 0,
                'adjusted_count': adjusted_count,
                'failed_count': failed_count,
                'type_statistics': type_stats,
                'margin_settings': margin_settings,
                'message': f"位置调整完成: {stats_message}, 失败{failed_count}个"
            }
            
        except Exception as e:
            logger.error(f"位置调整过程出错: {e}")
            return {
                'success': False,
                'adjusted_count': 0,
                'failed_count': len(modifications_applied),
                'message': f"位置调整失败: {e}"
            }

    def _realign_text_to_margin(self, page: fitz.Page, rect: fitz.Rect, text: str, fmt: Dict, target_margin: float, mod_type: str, line_no: str, original_is_bold: bool = True) -> Dict:
        """将文本重新对齐到指定边距"""
        try:
            # 确保文本清洁：去除前导/尾随空格
            clean_text = text.strip()
            logger.debug(f"原始文本: '{text}' -> 清洁文本: '{clean_text}'")
            
            # 计算右对齐位置
            fontsize = float(fmt.get('fontsize', 8.0))
            # ⭐ 使用传入的原始粗体属性，不从fmt读取（避免字体文件写入后识别错误）
            is_bold = original_is_bold
            flags = 16 if is_bold else 0
            logger.debug(f"使用原始粗体属性: is_bold={is_bold}, flags={flags}")
            
            # 获取字体信息来计算宽度
            original_fontname = fmt.get('fontname', 'Arial')
            
            # 使用紧凑模式计算文本宽度，确保右对齐精确
            text_width = self._calculate_compact_text_width(clean_text, fontsize, original_fontname, flags, is_bold)
            
            # 计算新的右对齐位置
            cell_right_edge = rect.x1
            
            # 检测并使用真实的表格边框线位置
            actual_border_x = self._detect_table_border_position(cell_right_edge, mod_type, line_no)
            if actual_border_x != cell_right_edge:
                logger.info(f"检测到真实边框位置: {actual_border_x:.2f} (原rect.x1: {cell_right_edge:.2f})")
                cell_right_edge = actual_border_x
            
            right_aligned_x = cell_right_edge - target_margin - text_width
            
            # 获取基线Y坐标
            baseline_y = fmt.get('baseline_y', rect.y1)
            obb = fmt.get('original_bbox')
            if obb and len(obb) >= 4:
                baseline_y = obb[3]
            
            new_insert_point = fitz.Point(right_aligned_x, baseline_y)
            
            logger.info(f"[{mod_type}] {line_no} 右对齐计算:")
            logger.info(f"  文本: '{clean_text}' | 字号: {fontsize:.1f}pt | 宽度: {text_width:.2f}px")
            logger.info(f"  边框位置: {cell_right_edge:.2f}px | 目标边距: {target_margin}px")
            logger.info(f"  计算位置: {cell_right_edge:.2f} - {target_margin} - {text_width:.2f} = {right_aligned_x:.2f}")
            logger.info(f"  最终坐标: ({right_aligned_x:.2f}, {baseline_y:.2f})")
            
            # 清除当前文本（使用安全边距）
            clear_rect = self._create_safe_rect(rect, margin=1.0)
            page.add_redact_annot(clear_rect, fill=(1, 1, 1))
            page.apply_redactions()
            logger.debug(f"已清除原文本区域: {clear_rect}")
            
            # 在新位置写入文本，优先使用原始字体逻辑
            color = fmt.get('color', 0)
            
            # 创建临时格式用于写入
            temp_fmt = dict(fmt)
            temp_fmt['baseline_y'] = baseline_y
            temp_fmt['original_bbox'] = [right_aligned_x, rect.y0, right_aligned_x + text_width, rect.y1]
            temp_fmt['flags'] = flags  # 使用正确的粗体标志
            
            # 先尝试原始字体候选 (使用清洁文本)
            temp_rect = fitz.Rect(right_aligned_x, rect.y0, right_aligned_x + text_width, rect.y1)
            success = self._try_write_with_original_font(page, temp_rect, clean_text, temp_fmt)
            
            if not success:
                # 回退到TextWriter方式
                page_index = page.number
                font_type = 'bold' if is_bold else 'regular'
                fontfile_path = self.embedded_fonts.get(page_index, {}).get(font_type)
                
                if not fontfile_path or not os.path.exists(fontfile_path):
                    error_msg = f"位置调整失败：页面{page_index+1}未找到{font_type}字体文件"
                    logger.error(error_msg)
                    raise Exception(error_msg)
                    
                try:
                    # 使用原始文本的实际高度，强制6和8适配
                    font_obj = fitz.Font(fontfile=fontfile_path)
                    tw = fitz.TextWriter(page.rect)
                    
                    # 获取原始文本的实际高度
                    original_bbox = temp_fmt.get('original_bbox')
                    if original_bbox and len(original_bbox) >= 4:
                        original_height = original_bbox[3] - original_bbox[1]
                        top_y = new_insert_point.y - original_height
                    else:
                        # 回退到标准数字高度
                        original_height = fontsize * 0.7
                        top_y = new_insert_point.y - original_height
                    
                    # 创建固定高度文本框，强制所有字符适配
                    text_bbox = fitz.Rect(
                        new_insert_point.x,
                        top_y,
                        new_insert_point.x + len(clean_text) * fontsize * 2,
                        top_y + original_height
                    )
                    
                    overflow = tw.fill_textbox(text_bbox, clean_text, font=font_obj, fontsize=fontsize, align=0, warn=False)
                    
                    # 检查溢出（overflow可能是int、float或其他类型）
                    has_overflow = False
                    try:
                        has_overflow = (isinstance(overflow, (int, float)) and overflow > 0)
                    except:
                        has_overflow = False
                    
                    if has_overflow:
                        # 溢出则扩展宽度
                        tw = fitz.TextWriter(page.rect)
                        text_bbox = fitz.Rect(new_insert_point.x, top_y, 
                                             new_insert_point.x + len(clean_text) * fontsize * 3, top_y + original_height)
                        tw.fill_textbox(text_bbox, clean_text, font=font_obj, fontsize=fontsize, align=0, warn=False)
                    
                    tw.write_text(page, color=color, morph=None)
                    logger.info(f"位置调整：使用Calibri字体(固定高度={original_height:.2f}) (粗体={is_bold})")
                except Exception as e:
                    error_msg = f"位置调整失败：TextWriter写入失败: {e}"
                    logger.error(error_msg)
                    raise Exception(error_msg)
            
            # 验证右对齐效果并进行二次修正
            # 传递字体文件路径供二次修正使用
            page_index = page.number
            font_type = 'bold' if is_bold else 'regular'
            used_fontfile = self.embedded_fonts.get(page_index, {}).get(font_type)
            
            final_position, final_margin = self._verify_and_correct_alignment(
                page, clean_text, new_insert_point, cell_right_edge, target_margin, 
                fontsize, used_fontfile, fmt, mod_type, line_no
            )
            
            if final_margin is not None:
                margin_status = "✓" if abs(final_margin - target_margin) <= 0.5 else "⚠"
                logger.info(f"{margin_status} [{mod_type}] {line_no} 位置调整完成: '{clean_text}' 最终右边距: {final_margin:.2f}px (目标: {target_margin}px)")
            else:
                logger.info(f"[{mod_type}] {line_no} 位置调整完成: '{clean_text}' -> {final_position}")
            
            # 计算最终的矩形范围
            final_text_width = cell_right_edge - final_position.x - (final_margin or target_margin)
            
            return {
                'success': True,
                'new_rect': [final_position.x, rect.y0, final_position.x + final_text_width, rect.y1],
                'new_position': [final_position.x, final_position.y],
                'actual_margin': final_margin,
                'text_width': final_text_width,
                'correction_applied': final_position.x != right_aligned_x
            }
            
        except Exception as e:
            logger.error(f"文本位置调整失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

    def _verify_right_alignment(self, page: fitz.Page, text: str, insert_point: fitz.Point, cell_right_edge: float, target_margin: float) -> Optional[float]:
        """验证文本右对齐效果，返回实际右边距"""
        try:
            # 在插入点附近搜索文本
            search_rect = fitz.Rect(insert_point.x - 10, insert_point.y - 10, cell_right_edge + 5, insert_point.y + 10)
            found = page.search_for(text, clip=search_rect)
            
            if found:
                actual_bbox = found[0]
                actual_right_edge = actual_bbox.x1
                actual_margin = cell_right_edge - actual_right_edge
                
                logger.debug(f"右对齐验证: 文本'{text}' 实际右边={actual_right_edge:.2f}, 单元格右边={cell_right_edge:.2f}, 边距={actual_margin:.2f}px")
                return actual_margin
            else:
                logger.debug(f"右对齐验证失败: 未在{search_rect}范围内找到文本'{text}'")
                return None
                
        except Exception as e:
            logger.debug(f"右对齐验证出错: {e}")
            return None

    def _verify_and_correct_alignment(self, page: fitz.Page, text: str, initial_point: fitz.Point, 
                                    cell_right_edge: float, target_margin: float, fontsize: float, 
                                    fontfile_path: Optional[str], fmt: Dict, mod_type: str, line_no: str) -> Tuple[fitz.Point, Optional[float]]:
        """验证文本右对齐效果，如果偏差过大则进行二次修正"""
        try:
            # 第一次验证
            actual_margin = self._verify_right_alignment(page, text, initial_point, cell_right_edge, target_margin)
            
            if actual_margin is None:
                logger.warning(f"[{mod_type}] {line_no} 无法验证文本位置，使用初始位置")
                return initial_point, None
            
            margin_error = abs(actual_margin - target_margin)
            logger.debug(f"[{mod_type}] {line_no} 初次验证: 实际边距={actual_margin:.2f}px, 偏差={margin_error:.2f}px")
            
            # 如果偏差在容错范围内，直接返回
            if margin_error <= 0.5:
                logger.debug(f"[{mod_type}] {line_no} 位置精度满足要求，无需修正")
                return initial_point, actual_margin
            
            # 偏差过大，需要二次修正
            logger.info(f"[{mod_type}] {line_no} 边距偏差{margin_error:.2f}px过大，启动二次修正")
            
            # 计算修正量：当前偏差量
            correction_offset = actual_margin - target_margin
            corrected_x = initial_point.x + correction_offset
            corrected_point = fitz.Point(corrected_x, initial_point.y)
            
            logger.info(f"[{mod_type}] {line_no} 修正计算: 原位置X={initial_point.x:.2f} + 修正量{correction_offset:.2f} = 新位置X={corrected_x:.2f}")
            
            # 清除当前文本
            search_rect = fitz.Rect(initial_point.x - 10, initial_point.y - 10, cell_right_edge + 5, initial_point.y + 10)
            found = page.search_for(text, clip=search_rect)
            if found:
                clear_rect = self._create_safe_rect(found[0], margin=1.0)
                page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                page.apply_redactions()
                logger.debug(f"[{mod_type}] {line_no} 已清除旧文本用于二次修正")
            
            # 在修正位置重新写入文本
            color = fmt.get('color', 0)
            flags = fmt.get('flags', 0)
            is_bold = bool(flags & 16)
            
            # 使用TextWriter进行写入
            if not fontfile_path or not os.path.exists(fontfile_path):
                error_msg = f"[{mod_type}] {line_no} 二次修正失败: 字体文件不可用 {fontfile_path}"
                logger.error(error_msg)
                raise Exception(error_msg)
                
            try:
                # 使用原始文本的实际高度，强制6和8适配
                font_obj = fitz.Font(fontfile=fontfile_path)
                tw = fitz.TextWriter(page.rect)
                
                # 获取原始文本的实际高度
                original_bbox = fmt.get('original_bbox')
                if original_bbox and len(original_bbox) >= 4:
                    original_height = original_bbox[3] - original_bbox[1]
                    top_y = corrected_point.y - original_height
                else:
                    # 回退到标准数字高度
                    original_height = fontsize * 0.7
                    top_y = corrected_point.y - original_height
                
                # 创建固定高度文本框，强制所有字符适配
                text_bbox = fitz.Rect(
                    corrected_point.x,
                    top_y,
                    corrected_point.x + len(text) * fontsize * 2,
                    top_y + original_height
                )
                
                overflow = tw.fill_textbox(text_bbox, text, font=font_obj, fontsize=fontsize, align=0, warn=False)
                
                # 检查溢出（overflow可能是int、float或其他类型）
                has_overflow = False
                try:
                    has_overflow = (isinstance(overflow, (int, float)) and overflow > 0)
                except:
                    has_overflow = False
                
                if has_overflow:
                    # 溢出则扩展宽度
                    tw = fitz.TextWriter(page.rect)
                    text_bbox = fitz.Rect(corrected_point.x, top_y,
                                         corrected_point.x + len(text) * fontsize * 3, top_y + original_height)
                    tw.fill_textbox(text_bbox, text, font=font_obj, fontsize=fontsize, align=0, warn=False)
                
                tw.write_text(page, color=color, morph=None)
                logger.info(f"[{mod_type}] {line_no} 二次修正: 使用Calibri字体(固定高度={original_height:.2f})")
            except Exception as e:
                error_msg = f"[{mod_type}] {line_no} 二次修正失败: TextWriter写入失败: {e}"
                logger.error(error_msg)
                raise Exception(error_msg)
            
            # 验证二次修正效果
            final_margin = self._verify_right_alignment(page, text, corrected_point, cell_right_edge, target_margin)
            
            if final_margin is not None:
                final_error = abs(final_margin - target_margin)
                if final_error <= margin_error:  # 修正有效
                    logger.info(f"[{mod_type}] {line_no} 二次修正成功: {actual_margin:.2f}px -> {final_margin:.2f}px (偏差: {final_error:.2f}px)")
                    return corrected_point, final_margin
                else:
                    logger.warning(f"[{mod_type}] {line_no} 二次修正未改善，保持原位置")
                    return initial_point, actual_margin
            else:
                logger.warning(f"[{mod_type}] {line_no} 二次修正后无法验证，使用修正位置")
                return corrected_point, None
                
        except Exception as e:
            logger.error(f"[{mod_type}] {line_no} 二次修正过程出错: {e}")
            return initial_point, actual_margin if 'actual_margin' in locals() else None

    def _detect_table_border_position(self, original_right_x: float, mod_type: str, line_no: str) -> float:
        """检测真实的表格边框线位置"""
        try:
            # 根据original_right_x值智能判断列类型和边框位置
            if original_right_x <= 450:  # 金额列范围
                # 金额列边框线位置（用户观察值）
                true_border_x = 408.5
                logger.debug(f"{mod_type}{line_no}: 金额列，使用真实边框位置 {true_border_x} (原始rect.x1: {original_right_x:.2f})")
                return true_border_x
            elif original_right_x > 550:  # 税费列范围
                # 税费列边框线位置（从日志分析：[553.2, 386.49, 587.30, 396.51]）
                true_border_x = 587.3
                logger.debug(f"{mod_type}{line_no}: 税费列，使用真实边框位置 {true_border_x} (原始rect.x1: {original_right_x:.2f})")
                return true_border_x
            else:
                # 中间位置，可能是其他列，使用原始位置
                logger.debug(f"{mod_type}{line_no}: 未知列位置，使用原始rect.x1: {original_right_x:.2f}")
                return original_right_x
                
        except Exception as e:
            logger.debug(f"边框位置检测失败: {e}")
            return original_right_x

    def _write_text_simple(self, page: fitz.Page, rect: fitz.Rect, text: str, fmt: Dict) -> bool:
        """使用TextWriter简单模式写入文本（用于税费初始替换）"""
        try:
            fontsize = float(fmt.get('fontsize', 8.0))
            flags = int(fmt.get('flags', 0))
            color = fmt.get('color', 0)
            is_bold = bool(flags & 16)
            
            # 使用原始位置
            insert_point = self._get_insert_point_from_format(fmt)
            
            # 获取字体文件路径
            page_index = page.number
            font_type = 'bold' if is_bold else 'regular'
            fontfile_path = self.embedded_fonts.get(page_index, {}).get(font_type)
            
            if not fontfile_path or not os.path.exists(fontfile_path):
                logger.warning(f"页面{page_index+1}未找到{font_type}字体文件路径")
                return False
            
            try:
                # ⭐ 使用简单的append模式（不使用fill_textbox）
                font_obj = fitz.Font(fontfile=fontfile_path)
                tw = fitz.TextWriter(page.rect)
                tw.append(insert_point, text, font=font_obj, fontsize=fontsize)
                tw.write_text(page, color=color)
                
                logger.info(f"✓ 成功使用TextWriter简单模式: {fontfile_path} (粗体={is_bold})")
                return True
            except Exception as e:
                logger.error(f"✗ TextWriter简单模式写入失败: {e}")
                return False
            
        except Exception as e:
            logger.error(f"简单写入过程出错: {e}")
            return False

    def _try_write_with_original_font(self, page: fitz.Page, rect: fitz.Rect, text: str, fmt: Dict) -> bool:
        """使用TextWriter和Calibri字体文件写入文本"""
        try:
            original_fontname = fmt.get('fontname', 'helv')
            fontsize = float(fmt.get('fontsize', 8.0))
            flags = int(fmt.get('flags', 0))
            color = fmt.get('color', 0)
            is_bold = bool(flags & 16)
            
            # 使用原始位置
            insert_point = self._get_insert_point_from_format(fmt)
            
            logger.debug(f"尝试使用TextWriter: {original_fontname}, flags={flags}, is_bold={is_bold}")
            
            # 获取字体文件路径
            page_index = page.number
            font_type = 'bold' if is_bold else 'regular'
            fontfile_path = self.embedded_fonts.get(page_index, {}).get(font_type)
            
            if not fontfile_path or not os.path.exists(fontfile_path):
                logger.warning(f"页面{page_index+1}未找到{font_type}字体文件路径")
                return False
            
            try:
                # ⭐ 改进方案：使用原始文本的实际高度，强制6和8适配
                font_obj = fitz.Font(fontfile=fontfile_path)
                tw = fitz.TextWriter(page.rect)
                
                # 获取原始文本的实际高度（从fmt中）
                original_bbox = fmt.get('original_bbox')
                if original_bbox and len(original_bbox) >= 4:
                    # 使用原始文本的实际高度作为固定高度
                    original_height = original_bbox[3] - original_bbox[1]
                    top_y = insert_point.y - original_height
                    
                    logger.debug(f"使用原始文本高度: {original_height:.2f}px")
                else:
                    # 如果没有原始bbox，使用标准数字高度（不包含6和8的上伸部分）
                    # 使用0.7作为标准数字高度（0,1,2,3,4,5,7,9）
                    original_height = fontsize * 0.7
                    top_y = insert_point.y - original_height
                    
                    logger.debug(f"使用标准数字高度: {original_height:.2f}px")
                
                # 创建固定高度的文本框，强制所有字符（包括6和8）适配
                text_bbox = fitz.Rect(
                    insert_point.x,
                    top_y,  # 固定顶部
                    insert_point.x + len(text) * fontsize * 2,
                    top_y + original_height  # 使用原始高度作为固定高度
                )
                
                # 使用fill_textbox强制适配，6和8会被自动缩放以适应固定高度
                overflow = tw.fill_textbox(
                    text_bbox,
                    text,
                    font=font_obj,
                    fontsize=fontsize,  # 初始字号
                    align=fitz.TEXT_ALIGN_LEFT,
                    warn=False
                )
                
                # 检查溢出（overflow可能是int、float或其他类型）
                has_overflow = False
                try:
                    has_overflow = (isinstance(overflow, (int, float)) and overflow > 0)
                except:
                    has_overflow = False
                
                if has_overflow:
                    # 如果溢出，说明文本太长（宽度问题），使用更宽的框
                    logger.warning(f"文本框宽度溢出: {overflow}字符，扩展宽度")
                    tw = fitz.TextWriter(page.rect)
                    text_bbox = fitz.Rect(
                        insert_point.x,
                        top_y,
                        insert_point.x + len(text) * fontsize * 3,  # 扩展宽度
                        top_y + original_height  # 保持固定高度
                    )
                    tw.fill_textbox(text_bbox, text, font=font_obj, fontsize=fontsize, align=0, warn=False)
                
                # 将TextWriter内容写入页面
                tw.write_text(page, color=color, morph=None)
                
                logger.info(f"✓ 使用Calibri字体(固定高度={original_height:.2f}): {fontfile_path}")
                return True
                
            except Exception as e:
                logger.error(f"✗ TextWriter写入失败: {e}")
                return False
            
        except Exception as e:
            logger.error(f"字体写入过程出错: {e}")
            return False


    def _get_font_candidates(self, original_fontname: str, flags: int) -> list:
        """获取字体候选列表，按优先级排序"""
        candidates = []
        
        # 1. 原始字体名称
        candidates.append(original_fontname)
        
        # 2. 映射字体
        mapped_font = self._map_to_pymupdf_font(original_fontname, flags)
        if mapped_font != original_fontname:
            candidates.append(mapped_font)
        
        # 3. 系统字体回退
        is_bold = bool(flags & 16)
        is_italic = bool(flags & 2)
        
        if is_bold and is_italic:
            candidates.extend(['helv-bolditalic', 'times-bolditalic', 'cour-bolditalic'])
        elif is_bold:
            candidates.extend(['helv-bold', 'times-bold', 'cour-bold'])
        elif is_italic:
            candidates.extend(['helv-italic', 'times-italic', 'cour-italic'])
        else:
            candidates.extend(['helv', 'times-roman', 'cour'])
        
        # 去重并保持顺序
        return list(dict.fromkeys(candidates))

    def _map_to_pymupdf_font(self, original_fontname: str, flags: int) -> str:
        """将原始字体名称映射到PyMuPDF支持的字体"""
        fontname_lower = original_fontname.lower()
        is_bold = bool(flags & 16)
        is_italic = bool(flags & 2)
        
        # 常见字体映射
        if 'calibri' in fontname_lower or 'arial' in fontname_lower:
            base_font = 'helv'
        elif 'times' in fontname_lower:
            base_font = 'times-roman'
        elif 'courier' in fontname_lower or 'mono' in fontname_lower:
            base_font = 'cour'
        else:
            base_font = 'helv'  # 默认
        
        # 添加样式
        if is_bold and is_italic:
            return f"{base_font}-bolditalic"
        elif is_bold:
            return f"{base_font}-bold"
        elif is_italic:
            return f"{base_font}-italic"
        else:
            return base_font

    def _calculate_text_width(self, text: str, fontsize: float, fontfile_path: str = None, 
                             fontname: str = None, flags: int = 0) -> float:
        """计算文本宽度 - 支持字体文件或字体名称估算"""
        # 如果提供字体文件，使用精确测量
        if fontfile_path and os.path.exists(fontfile_path):
            return self._measure_text_width_with_fontfile(text, fontsize, fontfile_path)
        
        # 否则使用字体名称估算
        return self._estimate_text_width_by_fontname(text, fontsize, fontname or 'helv', flags)

    def _measure_text_width_with_fontfile(self, text: str, fontsize: float, fontfile_path: str) -> float:
        """使用字体文件精确测量文本宽度"""
        try:
            # 确保测量的文本没有前导/尾随空格
            clean_text = text.strip()
            
            temp_doc = fitz.open()
            temp_page = temp_doc.new_page()
            
            # 插入清洁的文本进行测量
            temp_page.insert_text(fitz.Point(0, 100), clean_text, fontsize=fontsize, fontfile=fontfile_path)
            
            text_dict = temp_page.get_text("dict")
            if text_dict and 'blocks' in text_dict:
                for blk in text_dict['blocks']:
                    for ln in blk.get('lines', []):
                        for sp in ln.get('spans', []):
                            span_text = sp.get('text', '').strip()
                            if span_text == clean_text:
                                bbox = sp.get('bbox', [0, 0, 0, 0])
                                # 使用实际的文本边界，不包含额外间距
                                width = bbox[2] - bbox[0]
                                temp_doc.close()
                                logger.debug(f"精确测量文本宽度: '{clean_text}' = {width:.2f}px (原始: '{text}')")
                                return width
            
            temp_doc.close()
            logger.warning(f"未找到匹配的测量文本: '{clean_text}'")
        except Exception as e:
            logger.debug(f"精确测量失败: {e}")
        
        # 回退到估算
        return self._estimate_text_width_by_fontname(text.strip(), fontsize, 'Arial', 0)

    def _estimate_text_width_by_fontname(self, text: str, fontsize: float, fontname: str, flags: int) -> float:
        """根据字体名称估算文本宽度，针对Times-Bold字体进行优化"""
        fontname_lower = fontname.lower()
        clean_text = text.strip()
        
        # 针对不同字体的精确系数（基于实际测量优化）
        if 'times' in fontname_lower:
            if flags & 16:  # Times-Bold
                # 针对数字文本的精确系数
                if clean_text.replace('.', '').replace(',', '').isdigit():
                    # 数字文本使用经验优化的系数
                    char_count = len(clean_text)
                    if char_count <= 3:  # 如"100"
                        base_factor = 0.45
                    elif char_count <= 5:  # 如"15.00"
                        base_factor = 0.48
                    else:  # 更长的数字
                        base_factor = 0.50
                else:
                    base_factor = 0.52  # 普通Times-Bold文本
            else:
                base_factor = 0.48  # Times Regular
        elif 'courier' in fontname_lower or 'mono' in fontname_lower:
            base_factor = 0.6   # 等宽字体
        elif 'calibri' in fontname_lower or 'arial' in fontname_lower:
            base_factor = 0.5   # Arial/Calibri类字体
            if flags & 16:
                base_factor *= 1.08
        else:
            base_factor = 0.5   # 默认字体
            if flags & 16:
                base_factor *= 1.1
        
        width = len(clean_text) * fontsize * base_factor
        logger.debug(f"估算文本宽度: '{clean_text}' = {width:.2f}px (字体: {fontname}, 系数: {base_factor})")
        return width


    def _write_text_with_format(self, page: fitz.Page, rect: fitz.Rect, text: str, fmt: Dict):
        """使用TextWriter和Calibri字体在精确位置写入新文本"""
        logger.debug(f"写入文本: '{text}' 在rect={rect}")
        logger.debug(f"使用格式: {fmt}")
        
        fontsize = float(fmt.get('fontsize', 8.0))
        is_bold = bool(fmt.get('flags', 0) & 16)
        fontname = str(fmt.get('fontname', 'helv'))
        color = fmt.get('color', 0)

        logger.debug(f"字体属性: fontsize={fontsize}, is_bold={is_bold}, fontname='{fontname}'")

        # 使用原始文本的精确位置
        insert_point = self._get_insert_point_from_format(fmt)
        
        # 获取字体文件路径
        page_index = page.number
        font_type = 'bold' if is_bold else 'regular'
        fontfile_path = self.embedded_fonts.get(page_index, {}).get(font_type)
        
        if not fontfile_path or not os.path.exists(fontfile_path):
            error_msg = f"页面{page_index+1}未找到{font_type}字体文件"
            logger.error(error_msg)
            raise Exception(error_msg)
        
        try:
            # 使用原始文本的实际高度，强制6和8适配
            font_obj = fitz.Font(fontfile=fontfile_path)
            tw = fitz.TextWriter(page.rect)
            
            # 获取原始文本的实际高度
            original_bbox = fmt.get('original_bbox')
            if original_bbox and len(original_bbox) >= 4:
                original_height = original_bbox[3] - original_bbox[1]
                top_y = insert_point.y - original_height
                logger.debug(f"使用原始文本高度: {original_height:.2f}px")
            else:
                # 回退到标准数字高度
                original_height = fontsize * 0.7
                top_y = insert_point.y - original_height
                logger.debug(f"使用标准数字高度: {original_height:.2f}px")
            
            # 创建固定高度文本框，强制所有字符适配
            text_bbox = fitz.Rect(
                insert_point.x,
                top_y,
                insert_point.x + len(text) * fontsize * 2,
                top_y + original_height
            )
            
            overflow = tw.fill_textbox(text_bbox, text, font=font_obj, fontsize=fontsize, align=0, warn=False)
            
            # 检查溢出（overflow可能是int、float或其他类型）
            has_overflow = False
            try:
                has_overflow = (isinstance(overflow, (int, float)) and overflow > 0)
            except:
                has_overflow = False
            
            if has_overflow:
                # 溢出则扩展宽度
                tw = fitz.TextWriter(page.rect)
                text_bbox = fitz.Rect(insert_point.x, top_y,
                                     insert_point.x + len(text) * fontsize * 3, top_y + original_height)
                tw.fill_textbox(text_bbox, text, font=font_obj, fontsize=fontsize, align=0, warn=False)
            
            # 写入页面，使用morph=None确保无变形
            tw.write_text(page, color=color, morph=None)
            
            logger.info(f"✓ 成功使用Calibri字体(固定高度={original_height:.2f})写入: '{text}' -> {fontfile_path}")
            return
        except Exception as e:
            error_msg = f"使用TextWriter插入失败: {fontfile_path}, 错误: {e}"
            logger.error(error_msg)
            raise Exception(error_msg)

    def _get_insert_point_from_format(self, fmt: Dict) -> fitz.Point:
        """从格式信息中获取插入点"""
        original_bbox = fmt.get('original_bbox')
        if original_bbox and len(original_bbox) >= 4:
            # 使用原始span的精确位置
            x, y = float(original_bbox[0]), float(original_bbox[3])
            logger.debug(f"使用原始bbox位置: ({x}, {y})")
        else:
            # 回退到格式中的位置信息
            x = fmt.get('left_x', 0)
            y = fmt.get('baseline_y', 0)
            logger.debug(f"使用回退位置: ({x}, {y})")
        
        return fitz.Point(x, y)

    def _parse_rate(self, rate_raw) -> Optional[float]:
        """将税率解析为小数（0.075）。支持'7.5%'或0.075。"""
        logger.debug(f"解析税率: {rate_raw} (类型: {type(rate_raw)})")
        
        try:
            if rate_raw is None:
                logger.debug("税率为None，返回None")
                return None
            
            if isinstance(rate_raw, (int, float)):
                v = float(rate_raw)
                result = v if v <= 1.0 else v / 100.0
                logger.debug(f"数值税率: {v} -> {result}")
                return result
            
            s = str(rate_raw).strip().replace('%', '')
            logger.debug(f"字符串税率处理: '{rate_raw}' -> '{s}'")
            v = float(s)
            result = v / 100.0 if v > 1 else v
            logger.debug(f"解析结果: {v} -> {result}")
            return result
            
        except Exception as e:
            logger.warning(f"税率解析失败: '{rate_raw}' - {e}")
            return None

    # =============== 字体解析 / 兼容映射 ===============
    def _resolve_carlito_font_path(self, is_bold: bool) -> Optional[str]:
        """返回Calibri字体路径，优先使用容器内上传的字体文件"""
        try:
            here = os.path.dirname(os.path.abspath(__file__))
            project_fonts = os.path.abspath(os.path.join(here, '..', 'fonts'))
        except Exception:
            project_fonts = None

        candidates = []
        
        # ⭐ 最高优先级：容器内上传的Calibri字体文件
        candidates.extend([
            "/app/fonts/calibrib.ttf" if is_bold else "/app/fonts/calibri.ttf",
        ])
        
        # 次优先级：项目fonts目录
        if project_fonts:
            candidates.extend([
                os.path.join(project_fonts, "calibrib.ttf") if is_bold else os.path.join(project_fonts, "calibri.ttf"),
            ])
        
        # 备用路径1：项目fonts目录的其他名称
        candidates.extend([
            "/www/wwwroot/PDF-Modifer/MVP/fonts/calibrib.ttf" if is_bold else "/www/wwwroot/PDF-Modifer/MVP/fonts/calibri.ttf",
        ])
        
        # 备用路径2：如果没有regular，使用bold
        if not is_bold:
            candidates.extend([
                "/app/fonts/calibrib.ttf",
                os.path.join(project_fonts, "calibrib.ttf") if project_fonts else None,
                "/www/wwwroot/PDF-Modifer/MVP/fonts/calibrib.ttf",
            ])
        
        # 移除None值
        candidates = [c for c in candidates if c]
        
        for p in candidates:
            try:
                if os.path.exists(p):
                    logger.info(f"✓ 找到Calibri字体文件: {p}")
                    return p
                else:
                    logger.debug(f"字体文件不存在: {p}")
            except Exception as e:
                logger.debug(f"检查字体文件出错 {p}: {e}")
        
        logger.error(f"✗ 所有Calibri字体路径都不存在，已检查: {candidates}")
        return None
