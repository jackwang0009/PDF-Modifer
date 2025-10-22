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
import sys
from typing import Dict, List, Tuple, Optional

# 辅助函数：获取程序基础目录（兼容打包和开发环境）
def get_base_dir():
    """获取程序的基础目录，兼容PyInstaller打包环境和开发环境"""
    if getattr(sys, 'frozen', False):
        # 打包后的环境 - onedir模式下资源在_internal目录
        exe_dir = os.path.dirname(sys.executable)
        internal_dir = os.path.join(exe_dir, '_internal')
        # 如果_internal目录存在，优先使用它（onedir模式）
        if os.path.isdir(internal_dir):
            return internal_dir
        # 否则使用exe所在目录（onefile模式或旧版打包）
        return exe_dir
    else:
        # 开发环境
        return os.path.dirname(os.path.abspath(__file__))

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
            # 在打包环境或开发环境
            current_dir = get_base_dir()
            log_dir = os.path.join(current_dir, 'logs')
            log_file = os.path.join(log_dir, 'pdf_modifier.log')
        
        # 确保日志目录存在
        os.makedirs(log_dir, exist_ok=True)
        
        # 添加文件处理器
        file_handler = logging.FileHandler(log_file, encoding='utf-8')
        file_handler.setFormatter(logging.Formatter(
            '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
        ))
        handlers.append(file_handler)
        
        # print(f"日志文件已配置: {log_file}")  # 注释掉这行，避免GUI程序显示控制台信息
        
    except Exception as e:
        # print(f"无法创建日志文件，仅使用控制台输出: {e}")  # 注释掉，避免控制台输出
        pass  # 静默失败，只使用控制台输出
    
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
        self.font_cache = {}  # 字体对象缓存，避免重复创建 {fontfile_path: Font对象}
    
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
                        "taxes": [ 
                          {
                            "fee_bbox": [x0,y0,x1,y1], 
                            "rate": "7.5%",
                            "rate_bbox": [x0,y0,x1,y1]  # 可选，税率文本的bbox，用于Y轴对齐
                          }, 
                          ... 
                        ]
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

                # 跨页检测：分析金额坐标的页面分布（传入行号Y坐标用于判断）
                line_no_y = pos.get('line_no_y')  # 行号的Y坐标
                page_groups = self._detect_page_breaks_in_amounts(amt_rects, line_no_y)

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
                
                # 税费跨页检测：分析税费坐标的页面分布（传入行号Y坐标用于判断）
                tax_page_groups = self._detect_page_breaks_in_taxes(tax_items, line_no_y)
                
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
                    rate_bbox = tx.get('rate_bbox')  # 税率文本的bbox
                    logger.debug(f"商品{line_no}: 处理第{k}个税费项, fee_bbox={fee_bbox}, rate={rate_raw}, rate_bbox={rate_bbox}")
                    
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
                    tax_mod = {
                        'type': 'tax', 
                        'line_no': line_no, 
                        'page': page_index + 1, 
                        'rect': fee_bbox, 
                        'rate': rate_raw,
                        'original_is_bold': bool(fmt.get('flags', 0) & 16)  # 保存原始粗体属性
                    }
                    # 保存税率bbox，用于Y轴对齐
                    if rate_bbox and isinstance(rate_bbox, (list, tuple)) and len(rate_bbox) == 4:
                        tax_mod['rate_bbox'] = rate_bbox
                    results['modifications_applied'].append(tax_mod)

                total_tax_replacements += tax_replaced
                logger.info(f"商品{line_no}: 完成{tax_replaced}个税费的替换")

                # 处理 Merchandise Processing Fee (MPF)
                logger.info(f"商品{line_no}: 开始处理Merchandise Processing Fee")
                mpf_result = self._process_mpf_for_item(item, new_amount, page_hint)
                if mpf_result.get('success'):
                    logger.info(f"商品{line_no}: MPF修改成功 - {mpf_result.get('message')}")
                    if mpf_result.get('modification'):
                        results['modifications_applied'].append(mpf_result['modification'])
                else:
                    logger.warning(f"商品{line_no}: MPF处理失败或未找到 - {mpf_result.get('message')}")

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

            # 处理Total Duty总税费（自动计算所有商品税费之和）
            logger.info("开始计算并更新Total Duty总税费")
            
            # 计算所有已修改商品的税费总和
            total_duty = 0.0
            duty_count = 0
            for mod in results['modifications_applied']:
                if mod.get('type') == 'tax':
                    try:
                        # 从rect位置读取当前税费值
                        line_no = mod.get('line_no')
                        page_num = mod.get('page', 1)
                        rect_list = mod.get('rect', [])
                        
                        if rect_list and len(rect_list) == 4:
                            page_index = page_num - 1
                            if 0 <= page_index < len(self.doc):
                                page = self.doc[page_index]
                                rect = fitz.Rect(rect_list)
                                
                                # 读取当前税费值
                                text_dict = page.get_text("dict", clip=rect)
                                if text_dict and 'blocks' in text_dict:
                                    for blk in text_dict['blocks']:
                                        for ln in blk.get('lines', []):
                                            for sp in ln.get('spans', []):
                                                tax_text = sp.get('text', '').strip()
                                                if tax_text:
                                                    # 解析税费金额（移除逗号）
                                                    tax_val = float(tax_text.replace(',', ''))
                                                    total_duty += tax_val
                                                    duty_count += 1
                                                    logger.debug(f"商品{line_no}税费: {tax_val} (累计: {total_duty})")
                                                    break
                    except Exception as e:
                        logger.warning(f"读取商品{line_no}税费失败: {e}")
            
            logger.info(f"计算的Total Duty: {total_duty:.2f} (共{duty_count}个税费项)")
            
            if total_duty > 0:
                duty_result = self._update_total_duty(total_duty)
                if duty_result['success']:
                    logger.info(f"✓ Total Duty更新成功: {duty_result['message']}")
                    results['modifications_applied'].extend(duty_result.get('modifications', []))
                    results['steps_completed'].append('total_duty_updated')
                else:
                    logger.warning(f"Total Duty更新失败: {duty_result['message']}")
                    results['errors'].append(duty_result.get('error', 'total_duty_update_failed'))
            else:
                logger.warning("计算的总税费为0，跳过Total Duty更新")

            # 处理Total（总计）= Total Duty + Tax + Other
            logger.info("开始计算并更新Total（Duty + Tax + Other）")
            
            # 读取Tax和Other金额
            tax_amount = self._read_amount_from_range(
                page_index=0,  # 第一页
                x_min=551.00, x_max=589.78,
                y_min=571.95, y_max=601.60,
                label="Tax"
            )
            
            other_amount = self._read_amount_from_range(
                page_index=0,  # 第一页
                x_min=545.63, x_max=589.78,
                y_min=595.95, y_max=625.60,
                label="Other"
            )
            
            logger.info(f"读取到 Tax: {tax_amount:.2f}, Other: {other_amount:.2f}")
            
            # 计算Total = Duty + Tax + Other
            total_amount_sum = total_duty + tax_amount + other_amount
            logger.info(f"计算的Total: {total_duty:.2f} + {tax_amount:.2f} + {other_amount:.2f} = {total_amount_sum:.2f}")
            
            if total_amount_sum > 0:
                total_result = self._update_total_amount(total_amount_sum)
                if total_result['success']:
                    logger.info(f"✓ Total更新成功: {total_result['message']}")
                    results['modifications_applied'].extend(total_result.get('modifications', []))
                    results['steps_completed'].append('total_updated')
                else:
                    logger.warning(f"Total更新失败: {total_result['message']}")
                    results['errors'].append(total_result.get('error', 'total_update_failed'))
            else:
                logger.warning("计算的Total为0，跳过Total更新")

            # 位置调整：差异化边距设置 - 金额3.5px，税费0px，支持智能二次修正
            logger.info("开始进行位置调整，差异化边距设置: 金额3.5px, 税费0px (使用TextWriter API)")
            alignment_results = self._adjust_text_alignment(results['modifications_applied'])
            if alignment_results['success']:
                logger.info(f"位置调整完成：调整了{alignment_results['adjusted_count']}个文本位置")
                results['steps_completed'].append('position_alignment')
            else:
                logger.warning(f"位置调整部分失败：{alignment_results['message']}")

            # 保存（使用最大压缩和优化选项）
            logger.info(f"开始保存修改后的PDF到: {output_path}")
            self.doc.save(
                output_path,
                garbage=4,           # 最高级别的垃圾回收，移除未使用的对象
                deflate=True,        # 启用deflate压缩
                deflate_images=True, # 压缩图像
                deflate_fonts=True,  # 压缩字体（重要！）
                clean=True,          # 清理和优化PDF结构
                pretty=False,        # 不美化输出，减小文件大小
                linear=False,        # 不使用线性化（减小文件大小）
                no_new_id=True,      # 不生成新ID（减小文件大小）
            )
            self.doc.close()
            logger.info("PDF文件保存并关闭成功（已启用最大压缩优化）")
            
            # 清理字体缓存，释放内存
            self.font_cache.clear()
            logger.debug(f"已清理字体缓存")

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

    def _get_or_create_font(self, fontfile_path: str) -> fitz.Font:
        """
        获取或创建字体对象（使用缓存避免重复创建）
        
        Args:
            fontfile_path: 字体文件路径
            
        Returns:
            Font对象
        """
        if fontfile_path not in self.font_cache:
            logger.debug(f"创建新字体对象: {fontfile_path}")
            # ⭐ 如果是calibrib.ttf粗体文件，使用带粗体标记的名称
            if 'calibrib' in fontfile_path.lower():
                # 使用fontname参数明确指定为Calibri-Bold
                self.font_cache[fontfile_path] = fitz.Font(fontfile=fontfile_path, fontname="Calibri-Bold")
                logger.info(f"✓ 创建粗体字体对象: {fontfile_path} -> Calibri-Bold")
                try:
                    logger.info(f"   字体属性: name={self.font_cache[fontfile_path].name}, is_bold={getattr(self.font_cache[fontfile_path], 'is_bold', 'unknown')}")
                except Exception:
                    pass
            else:
                self.font_cache[fontfile_path] = fitz.Font(fontfile=fontfile_path)
                try:
                    logger.debug(f"字体属性: name={self.font_cache[fontfile_path].name}, is_bold={getattr(self.font_cache[fontfile_path], 'is_bold', 'unknown')}")
                except Exception:
                    pass
        else:
            logger.debug(f"使用缓存字体对象: {fontfile_path}")
        return self.font_cache[fontfile_path]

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
            
            # 格式化总金额（第一处：整数，不带小数点；第二处：保留2位小数）
            new_value_first = f"{int(total_amount)}"  # 第一处：整数
            new_value_second = f"{total_amount:.2f}"  # 第二处：带小数
            
            logger.info(f"开始更新Total Entered Value: 第一处={new_value_first}(整数), 第二处={new_value_second}(小数)")
            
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
                
                # ⭐ 记录修改前的原始坐标
                original_rect = [rect.x0, rect.y0, rect.x1, rect.y1]
                logger.info(f"=" * 60)
                logger.info(f"[Total Value 第一处] 开始更新")
                logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                
                # 获取原文本格式
                fmt = self._get_text_format_at_rect(page, rect)
                original_text = fmt.get('original_text', '').strip()
                logger.info(f"   原始文本: '{original_text}'")
                logger.info(f"   目标文本: '{new_value_first}' (整数格式)")
                logger.info(f"=" * 60)
                
                # 清除原文本
                clear_rect = self._create_safe_rect(rect, margin=1.0)
                page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                page.apply_redactions()
                
                # 使用Arial Bold字体写入新值（第一处：整数）
                success = self._write_text_with_arial_bold(page, rect, new_value_first, fmt)
                if not success:
                    logger.warning("Arial Bold写入失败，使用默认方法")
                    success = self._try_write_with_original_font(page, rect, new_value_first, fmt)
                    if not success:
                        self._write_text_with_format(page, rect, new_value_first, fmt)
                
                # ⭐ 打印修改完成后的总结
                logger.info(f"=" * 60)
                logger.info(f"[Total Value 第一处] 更新完成总结")
                logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                logger.info(f"📍 修改后最终坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}] (保持原位置)")
                logger.info(f"✓ 文本更新: '{original_text}' -> '{new_value_first}' (整数，Arial Bold字体)")
                logger.info(f"=" * 60)
                
                first_modification = {
                    'type': 'total_value',
                    'page': page_index + 1,
                    'rect': bbox,
                    'old_value': original_text,
                    'new_value': new_value_first,
                    'original_is_bold': bool(fmt.get('flags', 0) & 16),
                    'skip_alignment': True
                }
                
                # ⭐ 继续查找第二处总金额（最后一页的 "US $金额"，使用Calibri字体）
                second_modification = self._update_invoice_net_value(new_value_second)
                
                modifications = [first_modification]
                if second_modification:
                    modifications.append(second_modification)
                
                return {
                    'success': True,
                    'message': f'已更新为第一处:{new_value_first}(整数), 第二处:{new_value_second}(小数)（共更新{len(modifications)}处）',
                    'modifications': modifications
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
                                    
                                    # ⭐ 记录修改前的原始坐标
                                    original_rect = [amount_bbox[0], amount_bbox[1], amount_bbox[2], amount_bbox[3]]
                                    logger.info(f"=" * 60)
                                    logger.info(f"[Total Value 第一处] 开始更新")
                                    logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                                    logger.info(f"   原始文本: '{text}'")
                                    logger.info(f"   目标文本: '{new_value_first}' (整数格式)")
                                    logger.info(f"=" * 60)
                                    
                                    # 替换总金额
                                    amount_rect = fitz.Rect(amount_bbox)
                                    fmt = self._get_text_format_at_rect(page, amount_rect)
                                    
                                # ⭐ 第一步：清除原文本（使用原始矩形框）
                                clear_rect = self._create_safe_rect(amount_rect, margin=1.0)
                                page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                                page.apply_redactions()
                                logger.info(f"清除原文本，区域: [{clear_rect.x0:.2f}, {clear_rect.y0:.2f}, {clear_rect.x1:.2f}, {clear_rect.y1:.2f}]")
                                
                                # ⭐ 第二步：计算原始文本和新文本的宽度
                                fontsize = float(fmt.get('fontsize', 8.0))
                                original_fontname = fmt.get('fontname', 'Arial')
                                flags = int(fmt.get('flags', 0))
                                is_bold = bool(flags & 16)
                                
                                original_text_width = self._calculate_compact_text_width(
                                    text, fontsize, original_fontname, flags, is_bold
                                )
                                new_text_width = self._calculate_compact_text_width(
                                    new_value_first, fontsize, original_fontname, flags, is_bold
                                )
                                
                                logger.info(f"宽度计算: 原始'{text}'={original_text_width:.2f}px, 新'{new_value_first}'={new_text_width:.2f}px, 差异={new_text_width - original_text_width:+.2f}px")
                                
                                # ⭐ 第三步：计算调整后的坐标（保持右边界不变）
                                original_left_x = amount_bbox[0]
                                original_right_x = amount_bbox[2]
                                width_diff = new_text_width - original_text_width
                                
                                new_left_x = original_left_x - width_diff
                                new_right_x = original_right_x
                                
                                logger.info(f"坐标调整: 原[{original_left_x:.2f}, {amount_bbox[1]:.2f}, {original_right_x:.2f}, {amount_bbox[3]:.2f}]")
                                logger.info(f"        新[{new_left_x:.2f}, {amount_bbox[1]:.2f}, {new_right_x:.2f}, {amount_bbox[3]:.2f}] (左边界偏移{-width_diff:+.2f}px)")
                                
                                # ⭐ 第四步：更新fmt中的坐标信息
                                fmt['original_bbox'] = [new_left_x, amount_bbox[1], new_right_x, amount_bbox[3]]
                                fmt['left_x'] = new_left_x
                                fmt['baseline_y'] = amount_bbox[3]
                                
                                # ⭐ 第五步：在新坐标位置写入文本（使用Arial Bold字体，整数格式）
                                success = self._write_text_with_arial_bold(page, amount_rect, new_value_first, fmt)
                                if not success:
                                    logger.warning("Arial Bold写入失败，使用默认方法")
                                    success = self._try_write_with_original_font(page, amount_rect, new_value_first, fmt)
                                    if not success:
                                        self._write_text_with_format(page, amount_rect, new_value_first, fmt)
                                
                                # ⭐ 打印修改完成后的总结
                                final_right_x = new_left_x + new_text_width
                                logger.info("=" * 60)
                                logger.info(f"[Total Value 第一处] 更新完成总结")
                                logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                                logger.info(f"📍 修改后最终坐标: [{new_left_x:.2f}, {original_rect[1]:.2f}, {new_right_x:.2f}, {original_rect[3]:.2f}] (右边界保持不变)")
                                logger.info(f"✓ 文本更新: '{text}' -> '{new_value_first}' (整数，Arial Bold字体)")
                                logger.info(f"✓ 左边界偏移: {new_left_x - original_left_x:+.2f}px")
                                logger.info(f"✓ 实际右边界: {final_right_x:.2f}px (理论: {original_right_x:.2f}px, 偏差: {final_right_x - original_right_x:+.2f}px)")
                                logger.info(f"=" * 60)
                                
                                first_modification = {
                                    'type': 'total_value',
                                    'page': page_num + 1,
                                    'rect': amount_bbox,
                                    'old_value': text,
                                    'new_value': new_value_first,
                                    'original_is_bold': bool(fmt.get('flags', 0) & 16),
                                    'skip_alignment': True
                                }
                                
                                # ⭐ 继续查找第二处总金额（最后一页的 "US $金额"，使用Calibri字体）
                                second_modification = self._update_invoice_net_value(new_value_second)
                                
                                modifications = [first_modification]
                                if second_modification:
                                    modifications.append(second_modification)
                                
                                return {
                                    'success': True,
                                    'message': f'已更新为第一处:{new_value_first}(整数), 第二处:{new_value_second}(小数)（共更新{len(modifications)}处）',
                                    'modifications': modifications
                                }
                
                # 如果未找到第一处，也尝试更新第二处
                logger.warning("未找到Total Entered Value (第一处)，尝试更新第二处")
                second_modification = self._update_invoice_net_value(new_value_second)
                if second_modification:
                    return {
                        'success': True,
                        'message': f'已更新为{new_value_second}（仅更新第二处）',
                        'modifications': [second_modification]
                    }
                
                return {'success': False, 'error': '未找到Total Entered Value（两处均未找到）'}
                
        except Exception as e:
            logger.error(f"更新Total Entered Value失败: {e}", exc_info=True)
            return {'success': False, 'error': str(e)}

    def _read_amount_from_range(self, page_index: int, x_min: float, x_max: float, 
                                 y_min: float, y_max: float, label: str = "") -> float:
        """
        从指定范围读取金额
        
        Args:
            page_index: 页面索引（0-based）
            x_min, x_max: X轴范围
            y_min, y_max: Y轴范围
            label: 标签（用于日志）
            
        Returns:
            金额值（float），如果未找到返回0.0
        """
        try:
            if page_index < 0 or page_index >= len(self.doc):
                logger.warning(f"页面索引{page_index}超出范围")
                return 0.0
            
            page = self.doc[page_index]
            search_rect = fitz.Rect(x_min, y_min, x_max, y_max)
            
            logger.info(f"读取{label}金额，范围: X[{x_min}, {x_max}], Y[{y_min}, {y_max}]")
            
            # 在指定范围内获取文本
            text_dict = page.get_text("dict", clip=search_rect)
            
            # 查找数字文本
            for blk in text_dict.get('blocks', []):
                for ln in blk.get('lines', []):
                    for sp in ln.get('spans', []):
                        text = sp.get('text', '').strip()
                        # 判断是否为金额（数字，可能包含逗号和小数点）
                        clean_text = text.replace(',', '').replace('.', '').replace(' ', '')
                        if clean_text.isdigit() and len(clean_text) >= 1:
                            try:
                                amount = float(text.replace(',', ''))
                                logger.info(f"✓ 找到{label}金额: '{text}' = {amount}")
                                return amount
                            except ValueError:
                                logger.warning(f"无法解析{label}金额: '{text}'")
                                continue
            
            logger.warning(f"未在指定范围内找到{label}金额")
            return 0.0
            
        except Exception as e:
            logger.error(f"读取{label}金额失败: {e}", exc_info=True)
            return 0.0

    def _update_total_amount(self, total_amount: float) -> Dict:
        """
        更新Total总计金额（Duty + Tax + Other）
        
        Args:
            total_amount: 计算好的总计金额
            
        Returns:
            修改结果字典
        """
        try:
            # 格式化总计金额（带千分符，保留2位小数）
            new_value = f"{total_amount:,.2f}"
            
            logger.info(f"开始更新Total为: {new_value}")
            
            # 使用精确的搜索范围（第一页）
            search_x_min = 532.23
            search_x_max = 589.79
            search_y_min = 619.95
            search_y_max = 649.60
            search_rect = fitz.Rect(search_x_min, search_y_min, search_x_max, search_y_max)
            
            logger.info(f"Total查找范围（第一页）: X[{search_x_min}, {search_x_max}], Y[{search_y_min}, {search_y_max}]")
            
            # 只在第一页查找Total
            if len(self.doc) == 0:
                logger.warning("文档没有页面")
                return {'success': False, 'error': '文档没有页面'}
            
            page = self.doc[0]  # 第一页
            page_num = 0
            
            logger.info(f"在第1页查找Total")
            
            # 在指定范围内获取文本
            text_dict = page.get_text("dict", clip=search_rect)
            
            # 查找数字文本（总计金额）
            for blk in text_dict.get('blocks', []):
                for ln in blk.get('lines', []):
                    for sp in ln.get('spans', []):
                        text = sp.get('text', '').strip()
                        # 判断是否为金额（数字，可能包含逗号和小数点）
                        clean_text = text.replace(',', '').replace('.', '').replace(' ', '')
                        if clean_text.isdigit() and len(clean_text) >= 2:
                            total_bbox = sp.get('bbox')
                            logger.info(f"✓ 在第1页精确范围内找到Total: '{text}' 在坐标 {total_bbox}")
                            
                            # 记录修改前的原始坐标
                            original_rect = [total_bbox[0], total_bbox[1], total_bbox[2], total_bbox[3]]
                            logger.info(f"=" * 60)
                            logger.info(f"[Total] 开始更新")
                            logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                            logger.info(f"   原始文本: '{text}'")
                            logger.info(f"   目标文本: '{new_value}'")
                            logger.info(f"=" * 60)
                            
                            # 替换总计金额
                            total_rect = fitz.Rect(total_bbox)
                            fmt = self._get_text_format_at_rect(page, total_rect)
                            
                            # ⭐ 第一步：清除原文本（使用原始矩形框）
                            clear_rect = self._create_safe_rect(total_rect, margin=1.0)
                            page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                            page.apply_redactions()
                            logger.info(f"清除原文本，区域: [{clear_rect.x0:.2f}, {clear_rect.y0:.2f}, {clear_rect.x1:.2f}, {clear_rect.y1:.2f}]")
                            
                            # ⭐ 第二步：计算原始文本和新文本的宽度
                            fontsize = float(fmt.get('fontsize', 8.0))
                            original_fontname = fmt.get('fontname', 'Arial')
                            flags = int(fmt.get('flags', 0))
                            is_bold = bool(flags & 16)
                            
                            original_text_width = self._calculate_compact_text_width(
                                text, fontsize, original_fontname, flags, is_bold
                            )
                            new_text_width = self._calculate_compact_text_width(
                                new_value, fontsize, original_fontname, flags, is_bold
                            )
                            
                            logger.info(f"宽度计算: 原始'{text}'={original_text_width:.2f}px, 新'{new_value}'={new_text_width:.2f}px, 差异={new_text_width - original_text_width:+.2f}px")
                            
                            # ⭐ 第三步：计算调整后的坐标（保持右边界不变）
                            original_left_x = total_bbox[0]
                            original_right_x = total_bbox[2]
                            width_diff = new_text_width - original_text_width
                            
                            new_left_x = original_left_x - width_diff
                            new_right_x = original_right_x
                            
                            logger.info(f"坐标调整: 原[{original_left_x:.2f}, {total_bbox[1]:.2f}, {original_right_x:.2f}, {total_bbox[3]:.2f}]")
                            logger.info(f"        新[{new_left_x:.2f}, {total_bbox[1]:.2f}, {new_right_x:.2f}, {total_bbox[3]:.2f}] (左边界偏移{-width_diff:+.2f}px)")
                            
                            # ⭐ 第四步：更新fmt中的坐标信息
                            fmt['original_bbox'] = [new_left_x, total_bbox[1], new_right_x, total_bbox[3]]
                            fmt['left_x'] = new_left_x
                            fmt['baseline_y'] = total_bbox[3]
                            
                            # ⭐ 第五步：在新坐标位置写入文本（使用Arial Bold字体）
                            success = self._write_text_with_arial_bold(page, total_rect, new_value, fmt)
                            if not success:
                                logger.warning("Arial Bold写入失败，使用默认方法")
                                success = self._try_write_with_original_font(page, total_rect, new_value, fmt)
                                if not success:
                                    self._write_text_with_format(page, total_rect, new_value, fmt)
                            
                            # ⭐ 打印修改完成后的总结
                            final_right_x = new_left_x + new_text_width
                            logger.info("=" * 60)
                            logger.info(f"[Total] 更新完成总结")
                            logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                            logger.info(f"📍 修改后最终坐标: [{new_left_x:.2f}, {original_rect[1]:.2f}, {new_right_x:.2f}, {original_rect[3]:.2f}] (右边界保持不变)")
                            logger.info(f"✓ 文本更新: '{text}' -> '{new_value}'")
                            logger.info(f"✓ 左边界偏移: {new_left_x - original_left_x:+.2f}px")
                            logger.info(f"✓ 实际右边界: {final_right_x:.2f}px (理论: {original_right_x:.2f}px, 偏差: {final_right_x - original_right_x:+.2f}px)")
                            logger.info("=" * 60)
                            
                            return {
                                'success': True,
                                'message': f'已更新Total为{new_value}',
                                'modifications': [{
                                    'type': 'total',
                                    'page': page_num + 1,
                                    'rect': total_bbox,
                                    'old_value': text,
                                    'new_value': new_value,
                                    'original_is_bold': bool(fmt.get('flags', 0) & 16),
                                    'skip_alignment': True
                                }]
                            }
            
            logger.warning("未在第1页指定范围内找到Total")
            return {'success': False, 'error': '未找到Total'}
            
        except Exception as e:
            logger.error(f"更新Total失败: {e}", exc_info=True)
            return {'success': False, 'error': str(e)}

    def _update_total_duty(self, total_duty: float) -> Dict:
        """
        更新Total Duty总税费
        
        Args:
            total_duty: 计算好的总税费（所有商品税费之和）
            
        Returns:
            修改结果字典
        """
        try:
            # 格式化总税费（带千分符，保留2位小数）
            new_value = f"{total_duty:,.2f}"
            
            logger.info(f"开始更新Total Duty为: {new_value}")
            
            # 使用精确的搜索范围（只在第一页查找）
            search_x_min = 532.23
            search_x_max = 589.79
            search_y_min = 553.95
            search_y_max = 583.60
            search_rect = fitz.Rect(search_x_min, search_y_min, search_x_max, search_y_max)
            
            logger.info(f"Total Duty查找范围（第一页）: X[{search_x_min}, {search_x_max}], Y[{search_y_min}, {search_y_max}]")
            
            # 只在第一页查找Total Duty
            if len(self.doc) == 0:
                logger.warning("文档没有页面")
                return {'success': False, 'error': '文档没有页面'}
            
            page = self.doc[0]  # 第一页
            page_num = 0
            
            logger.info(f"在第1页查找Total Duty")
            
            # 在指定范围内获取文本
            text_dict = page.get_text("dict", clip=search_rect)
            
            # 查找数字文本（总税费）
            for blk in text_dict.get('blocks', []):
                for ln in blk.get('lines', []):
                    for sp in ln.get('spans', []):
                        text = sp.get('text', '').strip()
                        # 判断是否为金额（数字，可能包含逗号和小数点）
                        clean_text = text.replace(',', '').replace('.', '').replace(' ', '')
                        if clean_text.isdigit() and len(clean_text) >= 2:
                            duty_bbox = sp.get('bbox')
                            logger.info(f"✓ 在第1页精确范围内找到Total Duty: '{text}' 在坐标 {duty_bbox}")
                            
                            # 记录修改前的原始坐标
                            original_rect = [duty_bbox[0], duty_bbox[1], duty_bbox[2], duty_bbox[3]]
                            logger.info(f"=" * 60)
                            logger.info(f"[Total Duty] 开始更新")
                            logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                            logger.info(f"   原始文本: '{text}'")
                            logger.info(f"   目标文本: '{new_value}'")
                            logger.info(f"=" * 60)
                            
                            # 替换总税费
                            duty_rect = fitz.Rect(duty_bbox)
                            fmt = self._get_text_format_at_rect(page, duty_rect)
                            
                            # ⭐ 第一步：清除原文本（使用原始矩形框）
                            clear_rect = self._create_safe_rect(duty_rect, margin=1.0)
                            page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                            page.apply_redactions()
                            logger.info(f"清除原文本，区域: [{clear_rect.x0:.2f}, {clear_rect.y0:.2f}, {clear_rect.x1:.2f}, {clear_rect.y1:.2f}]")
                            
                            # ⭐ 第二步：计算原始文本和新文本的宽度
                            fontsize = float(fmt.get('fontsize', 8.0))
                            original_fontname = fmt.get('fontname', 'Arial')
                            flags = int(fmt.get('flags', 0))
                            is_bold = bool(flags & 16)
                            
                            original_text_width = self._calculate_compact_text_width(
                                text, fontsize, original_fontname, flags, is_bold
                            )
                            new_text_width = self._calculate_compact_text_width(
                                new_value, fontsize, original_fontname, flags, is_bold
                            )
                            
                            logger.info(f"宽度计算: 原始'{text}'={original_text_width:.2f}px, 新'{new_value}'={new_text_width:.2f}px, 差异={new_text_width - original_text_width:+.2f}px")
                            
                            # ⭐ 第三步：计算调整后的坐标（保持右边界不变）
                            original_left_x = duty_bbox[0]
                            original_right_x = duty_bbox[2]
                            width_diff = new_text_width - original_text_width
                            
                            new_left_x = original_left_x - width_diff
                            new_right_x = original_right_x
                            
                            logger.info(f"坐标调整: 原[{original_left_x:.2f}, {duty_bbox[1]:.2f}, {original_right_x:.2f}, {duty_bbox[3]:.2f}]")
                            logger.info(f"        新[{new_left_x:.2f}, {duty_bbox[1]:.2f}, {new_right_x:.2f}, {duty_bbox[3]:.2f}] (左边界偏移{-width_diff:+.2f}px)")
                            
                            # ⭐ 第四步：更新fmt中的坐标信息
                            fmt['original_bbox'] = [new_left_x, duty_bbox[1], new_right_x, duty_bbox[3]]
                            fmt['left_x'] = new_left_x
                            fmt['baseline_y'] = duty_bbox[3]
                            
                            # ⭐ 第五步：在新坐标位置写入文本（使用Arial Bold字体）
                            success = self._write_text_with_arial_bold(page, duty_rect, new_value, fmt)
                            if not success:
                                logger.warning("Arial Bold写入失败，使用默认方法")
                                success = self._try_write_with_original_font(page, duty_rect, new_value, fmt)
                                if not success:
                                    self._write_text_with_format(page, duty_rect, new_value, fmt)
                            
                            # ⭐ 打印修改完成后的总结
                            final_right_x = new_left_x + new_text_width
                            logger.info(f"=" * 60)
                            logger.info(f"[Total Duty] 更新完成总结")
                            logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                            logger.info(f"📍 修改后最终坐标: [{new_left_x:.2f}, {original_rect[1]:.2f}, {new_right_x:.2f}, {original_rect[3]:.2f}] (右边界保持不变)")
                            logger.info(f"✓ 文本更新: '{text}' -> '{new_value}'")
                            logger.info(f"✓ 左边界偏移: {new_left_x - original_left_x:+.2f}px")
                            logger.info(f"✓ 实际右边界: {final_right_x:.2f}px (理论: {original_right_x:.2f}px, 偏差: {final_right_x - original_right_x:+.2f}px)")
                            logger.info(f"=" * 60)
                            
                            return {
                                'success': True,
                                'message': f'已更新Total Duty为{new_value}',
                                'modifications': [{
                                    'type': 'total_duty',
                                    'page': page_num + 1,
                                    'rect': duty_bbox,
                                    'old_value': text,
                                    'new_value': new_value,
                                    'original_is_bold': bool(fmt.get('flags', 0) & 16),
                                    'skip_alignment': True
                                }]
                            }
            
            logger.warning("未在第1页指定范围内找到Total Duty")
            return {'success': False, 'error': '未找到Total Duty'}
            
        except Exception as e:
            logger.error(f"更新Total Duty失败: {e}", exc_info=True)
            return {'success': False, 'error': str(e)}

    def _update_invoice_net_value(self, total_amount_str: str) -> Optional[Dict]:
        """
        更新最后一页的Invoice/Net Entered Value（格式：US $金额）
        只修改金额部分，保留币种前缀
        
        策略：
        1. 找到包含"Invoice/Net Entered"的文本行，获取该行的Y坐标
        2. 在X轴[140, 380], Y轴[Invoice_y ± 20]范围内查找金额
        
        Args:
            total_amount_str: 新的金额字符串（如"3164.40"）
            
        Returns:
            修改信息字典或None
        """
        try:
            import re
            # 在最后一页查找
            last_page_index = len(self.doc) - 1
            if last_page_index < 0:
                logger.warning("文档没有页面")
                return None
            
            page = self.doc[last_page_index]
            logger.info(f"在最后一页(第{last_page_index + 1}页)查找Invoice/Net Entered Value金额...")
            
            # 获取整页文本
            text_dict = page.get_text("dict")
            
            # ⭐ 第一步：找到包含"Invoice/Net Entered"的文本行，获取该行的Y坐标
            invoice_y = None
            for blk in text_dict.get('blocks', []):
                for ln in blk.get('lines', []):
                    # 收集这一行的所有文本
                    line_text = ""
                    line_y_min = None
                    line_y_max = None
                    for sp in ln.get('spans', []):
                        sp_text = sp.get('text', '').strip()
                        line_text += sp_text + " "
                        sp_bbox = sp.get('bbox', [])
                        if line_y_min is None:
                            line_y_min = sp_bbox[1]  # 顶部Y
                            line_y_max = sp_bbox[3]  # 底部Y
                        else:
                            line_y_min = min(line_y_min, sp_bbox[1])
                            line_y_max = max(line_y_max, sp_bbox[3])
                    
                    # 检查是否包含"Invoice/Net Entered Value"（排除"Invoice Number"）
                    if ('Invoice' in line_text or 'Net Entered' in line_text) and 'Value' in line_text:
                        # 使用该行的中间Y坐标
                        invoice_y = (line_y_min + line_y_max) / 2
                        logger.info(f"✓ 找到 'Invoice/Net Entered' 行: '{line_text.strip()}'")
                        logger.info(f"   行Y坐标范围: [{line_y_min:.2f}, {line_y_max:.2f}], 中间Y: {invoice_y:.2f}")
                        break
                if invoice_y:
                    break
            
            if invoice_y is None:
                logger.warning("未找到 'Invoice/Net Entered' 文本行，无法确定查找范围")
                return None
            
            # ⭐ 第二步：在指定范围内查找金额
            # X轴范围：[280, 380]（精确定位到金额列，排除左侧标签）
            # Y轴范围：[Invoice_y ± 10]（适度扩大容差）
            search_x_min = 280
            search_x_max = 380
            search_y_min = invoice_y - 10
            search_y_max = invoice_y + 10
            search_rect = fitz.Rect(search_x_min, search_y_min, search_x_max, search_y_max)
            
            logger.info(f"查找范围: X[{search_x_min}, {search_x_max}], Y[{search_y_min:.2f}, {search_y_max:.2f}] (Invoice/Net Entered Value行Y ± 10)")
            
            # 在指定范围内获取文本
            text_dict_in_range = page.get_text("dict", clip=search_rect)
            
            # 查找金额数字
            for blk in text_dict_in_range.get('blocks', []):
                for ln in blk.get('lines', []):
                    for sp in ln.get('spans', []):
                        sp_text = sp.get('text', '').strip()
                        sp_bbox = sp.get('bbox', [])
                        
                        # 检查是否为金额数字（可能包含$, 逗号和小数点）
                        # 移除$符号、逗号、小数点、空格后，应该是纯数字
                        clean_text = sp_text.replace('$', '').replace(',', '').replace('.', '').replace(' ', '').replace('US', '')
                        
                        if clean_text.isdigit() and len(clean_text) >= 2:  # 至少2位数字
                            # 从原始文本中提取纯数字金额（去除US $前缀）
                            # 匹配数字金额部分（可能带逗号）
                            match = re.search(r'[\d,]+\.?\d*', sp_text)
                            if match:
                                original_amount = match.group()
                                logger.info(f"✓ 找到金额: '{original_amount}' (完整文本: '{sp_text}') 在坐标 {sp_bbox}")
                                
                                # ⭐ 记录修改前的原始坐标
                                original_rect = [sp_bbox[0], sp_bbox[1], sp_bbox[2], sp_bbox[3]]
                                logger.info(f"=" * 60)
                                logger.info(f"[Total Value 第二处 - Invoice/Net] 开始更新")
                                logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                                logger.info(f"   完整文本: '{sp_text}'")
                                logger.info(f"   原始金额: '{original_amount}'")
                                logger.info(f"   目标金额: '{total_amount_str}' (带小数，Calibri字体)")
                                logger.info(f"=" * 60)
                                
                                # 获取原文本格式
                                amount_rect = fitz.Rect(sp_bbox)
                                fmt = self._get_text_format_at_rect(page, amount_rect)
                                
                                # ⭐ 第一步：清除原文本（使用原始矩形框）
                                clear_rect = self._create_safe_rect(amount_rect, margin=1.0)
                                page.add_redact_annot(clear_rect, fill=(1, 1, 1))
                                page.apply_redactions()
                                logger.info(f"清除原文本，区域: [{clear_rect.x0:.2f}, {clear_rect.y0:.2f}, {clear_rect.x1:.2f}, {clear_rect.y1:.2f}]")
                                
                                # ⭐ 第二步：构造新完整文本
                                new_full_text = sp_text.replace(original_amount, total_amount_str)
                                logger.info(f"构造新完整文本: '{new_full_text}'")
                                
                                # ⭐ 第三步：计算原始文本和新文本的宽度
                                fontsize = float(fmt.get('fontsize', 8.0))
                                original_fontname = fmt.get('fontname', 'Calibri')
                                flags = int(fmt.get('flags', 0))
                                is_bold = bool(flags & 16)
                                
                                # 计算原始文本宽度
                                original_text_width = self._calculate_compact_text_width(
                                    sp_text, fontsize, original_fontname, flags, is_bold
                                )
                                # 计算新文本宽度
                                new_text_width = self._calculate_compact_text_width(
                                    new_full_text, fontsize, original_fontname, flags, is_bold
                                )
                                
                                logger.info(f"=" * 60)
                                logger.info(f"宽度计算:")
                                logger.info(f"  原始文本: '{sp_text}' = {original_text_width:.2f}px")
                                logger.info(f"  新文本: '{new_full_text}' = {new_text_width:.2f}px")
                                logger.info(f"  宽度差异: {new_text_width - original_text_width:+.2f}px")
                                
                                # ⭐ 第四步：计算调整后的坐标（保持右边界不变）
                                original_left_x = sp_bbox[0]
                                original_right_x = sp_bbox[2]
                                width_diff = new_text_width - original_text_width
                                
                                # 直接使用宽度差异，不增加冗余
                                if width_diff > 0:
                                    direction = "向左平移"
                                elif width_diff < 0:
                                    direction = "向右平移"
                                else:
                                    direction = "保持不变"
                                
                                new_left_x = original_left_x - width_diff
                                new_right_x = original_right_x  # 保持右边界不变
                                
                                logger.info(f"坐标调整:")
                                logger.info(f"  原左边界: {original_left_x:.2f}")
                                logger.info(f"  宽度差异: {width_diff:+.2f}px")
                                logger.info(f"  方向: {direction}")
                                logger.info(f"  新左边界: {new_left_x:.2f} (偏移: {-width_diff:+.2f}px)")
                                logger.info(f"  右边界保持: {original_right_x:.2f}")
                                logger.info(f"  原坐标: [{original_left_x:.2f}, {sp_bbox[1]:.2f}, {original_right_x:.2f}, {sp_bbox[3]:.2f}]")
                                logger.info(f"  新坐标: [{new_left_x:.2f}, {sp_bbox[1]:.2f}, {new_right_x:.2f}, {sp_bbox[3]:.2f}]")
                                logger.info(f"=" * 60)
                                
                                # ⭐ 第五步：更新fmt中的坐标信息（使用新坐标）
                                fmt['original_bbox'] = [
                                    new_left_x,      # 新的左边界X
                                    sp_bbox[1],      # 保持原顶部Y
                                    new_right_x,     # 保持原右边界X
                                    sp_bbox[3]       # 保持原底部Y（基线）
                                ]
                                fmt['left_x'] = new_left_x
                                fmt['baseline_y'] = sp_bbox[3]
                                
                                # ⭐ 第六步：在新坐标位置写入文本（保留US $前缀，使用Calibri字体）
                                success = self._try_write_with_original_font(page, amount_rect, new_full_text, fmt)
                                if not success:
                                    self._write_text_with_format(page, amount_rect, new_full_text, fmt)
                                
                                # ⭐ 计算最终坐标和边距
                                final_right_x = new_left_x + new_text_width
                                actual_right_shift = final_right_x - original_right_x
                                
                                # ⭐ 打印修改完成后的总结
                                logger.info(f"=" * 60)
                                logger.info(f"[Total Value 第二处 - Invoice/Net] 更新完成总结")
                                logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
                                logger.info(f"📍 修改后最终坐标: [{new_left_x:.2f}, {original_rect[1]:.2f}, {new_right_x:.2f}, {original_rect[3]:.2f}] (右边界保持不变)")
                                logger.info(f"✓ 完整文本更新: '{sp_text}' -> '{new_full_text}' (Calibri字体)")
                                logger.info(f"✓ 金额更新: '{original_amount}' -> '{total_amount_str}' (带小数)")
                                logger.info(f"✓ 左边界偏移: {new_left_x - original_left_x:+.2f}px")
                                logger.info(f"✓ 实际右边界: {final_right_x:.2f}px (理论: {original_right_x:.2f}px, 偏差: {actual_right_shift:+.2f}px)")
                                logger.info(f"=" * 60)
                                
                                return {
                                    'type': 'total_value_invoice',
                                    'page': last_page_index + 1,
                                    'rect': sp_bbox,
                                    'old_value': original_amount,
                                    'new_value': total_amount_str,
                                    'new_full_text': new_full_text,  # 完整文本（包括"US $"前缀）
                                    'original_is_bold': bool(fmt.get('flags', 0) & 16),
                                    'skip_alignment': True  # ⭐ 跳过二次位置调整，保持首次替换的位置
                                }
            
            logger.warning("未在指定范围内找到金额数字")
            return None
            
        except Exception as e:
            logger.error(f"更新Invoice/Net Entered Value失败: {e}", exc_info=True)
            return None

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
        """配置Calibri字体路径（不预嵌入，使用时自动字体子集化）"""
        try:
            # ⭐ 优先使用本地fonts文件夹中的字体
            current_dir = get_base_dir()
            local_bold_path = os.path.join(current_dir, 'fonts', 'calibrib.ttf')
            
            # 字体路径候选列表（按优先级）
            bold_path_candidates = [
                local_bold_path,                              # 本地fonts文件夹 ⭐ 最高优先级
                "/app/fonts/calibrib.ttf",                   # 容器环境
                "/www/wwwroot/PDF-Modifer/MVP/fonts/calibrib.ttf",  # 服务器环境
                "/app/fonts/Carlito-Bold.ttf",               # 备用字体
            ]
            
            # 查找可用的bold字体
            bold_path = None
            for path in bold_path_candidates:
                if os.path.exists(path):
                    bold_path = path
                    logger.info(f"✓ 找到Calibri Bold字体: {path}")
                    break
            
            if not bold_path:
                logger.error(f"✗ 未找到Calibri Bold字体，已尝试路径: {bold_path_candidates}")
                return
            
            logger.info(f"✓ 配置Calibri-Bold字体路径（使用字体子集化，减小文件大小）")
            
            # ⚠️ 不再使用 insert_font 预嵌入字体，而是让 TextWriter 在实际使用时自动进行字体子集化
            # 这样只会嵌入实际使用的字符，大幅减小文件大小
            
            # 为所有页面配置字体路径
            for page_num in range(len(self.doc)):
                self.embedded_fonts[page_num] = {
                    'bold': bold_path,
                    'regular': bold_path  # regular也使用粗体
                }
            
            logger.info(f"✓ 字体配置完成，已为{len(self.doc)}个页面配置Calibri-Bold字体")
            logger.info(f"   使用字体: {bold_path} (bold和regular统一使用此字体)")
            logger.info(f"   优化策略: 使用字体子集化，只嵌入实际使用的字符")
                    
        except Exception as e:
            logger.error(f"嵌入Calibri字体失败: {e}")
            # 即使失败，也要设置默认路径避免后续错误
            fallback_path = "/app/fonts/Carlito-Bold.ttf"
            for page_num in range(len(self.doc)):
                self.embedded_fonts[page_num] = {
                    'bold': fallback_path,
                    'regular': fallback_path
                }

    def _detect_page_breaks_in_amounts(self, amounts: List[List[float]], line_no_y: Optional[float] = None) -> Dict[int, List[int]]:
        """
        检测金额坐标列表中的跨页情况，返回页面分组
        
        Args:
            amounts: 金额坐标列表 [[x0,y0,x1,y1], ...]
            line_no_y: 行号的Y坐标（可选），用于判断行号在页面底部、金额在下一页顶部的跨页情况
            
        Returns:
            Dict[page_index, List[amount_indices]] 页面索引到金额索引列表的映射
        """
        if not amounts:
            return {}
            
        logger.debug(f"开始检测{len(amounts)}个金额坐标的跨页情况（行号Y={line_no_y}）")
        
        # 提取所有Y坐标（使用y0作为参考点）
        y_coords = []
        for i, amt_rect in enumerate(amounts):
            if isinstance(amt_rect, (list, tuple)) and len(amt_rect) >= 4:
                y_coords.append((i, amt_rect[1]))  # (索引, y0坐标)
        
        if not y_coords:
            return {}
            
        logger.debug(f"Y坐标序列: {[f'{i}:{y:.1f}' for i, y in y_coords]}")
        
        # ⭐ 新增：检测行号在页面底部、金额在页面顶部的跨页情况
        first_amount_y = y_coords[0][1]
        if line_no_y is not None and first_amount_y < line_no_y:
            # 金额Y坐标小于行号Y坐标，说明金额在下一页
            y_diff = line_no_y - first_amount_y
            logger.warning(f"⚠️ 检测到特殊跨页：行号Y={line_no_y:.1f} > 第一个金额Y={first_amount_y:.1f}（差值{y_diff:.1f}px）")
            logger.info(f"判定：行号在当前页底部，金额在下一页顶部 → 所有金额应在下一页修改")
            
            # 所有金额都分配到下一页（page_offset=1）
            page_groups = {1: list(range(len(amounts)))}
            logger.info(f"跨页检测完成（特殊情况），分组结果: {dict((k+1, v) for k, v in page_groups.items())}")
            return page_groups
        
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

    def _detect_page_breaks_in_taxes(self, tax_items: List[Dict], line_no_y: Optional[float] = None) -> Dict[int, List[int]]:
        """
        检测税费坐标列表中的跨页情况，返回页面分组
        
        Args:
            tax_items: 税费项列表 [{"fee_bbox": [x0,y0,x1,y1], "rate": "7.5%"}, ...]
            line_no_y: 行号的Y坐标（可选），用于判断行号在页面底部、税费在下一页顶部的跨页情况
            
        Returns:
            Dict[page_index, List[tax_indices]] 页面索引到税费索引列表的映射
        """
        if not tax_items:
            return {}
            
        logger.debug(f"开始检测{len(tax_items)}个税费坐标的跨页情况（行号Y={line_no_y}）")
        
        # 提取所有税费的Y坐标
        y_coords = []
        for i, tax_item in enumerate(tax_items):
            fee_bbox = tax_item.get('fee_bbox') or tax_item.get('bbox')
            if isinstance(fee_bbox, (list, tuple)) and len(fee_bbox) >= 4:
                y_coords.append((i, fee_bbox[1]))  # (索引, y0坐标)
        
        if not y_coords:
            return {}
            
        logger.debug(f"税费Y坐标序列: {[f'{i}:{y:.1f}' for i, y in y_coords]}")
        
        # ⭐ 新增：检测行号在页面底部、税费在页面顶部的跨页情况
        first_tax_y = y_coords[0][1]
        if line_no_y is not None and first_tax_y < line_no_y:
            # 税费Y坐标小于行号Y坐标，说明税费在下一页
            y_diff = line_no_y - first_tax_y
            logger.warning(f"⚠️ 检测到特殊跨页：行号Y={line_no_y:.1f} > 第一个税费Y={first_tax_y:.1f}（差值{y_diff:.1f}px）")
            logger.info(f"判定：行号在当前页底部，税费在下一页顶部 → 所有税费应在下一页修改")
            
            # 所有税费都分配到下一页（page_offset=1）
            page_groups = {1: list(range(len(tax_items)))}
            logger.info(f"税费跨页检测完成（特殊情况），分组结果: {dict((k+1, v) for k, v in page_groups.items())}")
            return page_groups
        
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
        """调整所有修改过的文本位置，金额右对齐到3.5px，税费右对齐到0px，同时调整Y轴与税率对齐"""
        try:
            adjusted_count = 0
            failed_count = 0
            
            # 差异化边距设置
            margin_settings = {
                'amount': 3.5,              # 商品金额边距
                'tax': 0,                   # 税费边距
                'mpf': 0,                   # MPF金额边距（右对齐到边框线）
                'total_value_invoice': 0    # Invoice/Net Entered Value边距（整体右对齐到边框线）
            }
            
            logger.info(f"开始调整{len(modifications_applied)}个文本位置，差异化边距: 金额{margin_settings['amount']}px, 税费{margin_settings['tax']}px, MPF{margin_settings['mpf']}px, Invoice/Net Value{margin_settings['total_value_invoice']}px，同时进行Y轴对齐")
            
            # ⭐ 第一步：收集每个商品的税率文本顶部Y坐标（并分析实际文本位置）
            items_rate_y0 = {}  # {line_no: rate_top_y}
            for mod in modifications_applied:
                if mod.get('type') == 'tax':
                    rate_bbox = mod.get('rate_bbox')
                    line_no = mod.get('line_no')
                    page_num = mod.get('page', 1)
                    
                    if rate_bbox and len(rate_bbox) >= 4 and line_no:
                        # 提取税率文本的顶部Y坐标（bbox格式：[x0, y0, x1, y1]）
                        rate_top_y = rate_bbox[1]  # Y0 = 顶部（可能包含空白）
                        
                        # ⭐ 读取税率文本的实际内容和精确位置
                        try:
                            page_index = page_num - 1
                            if 0 <= page_index < len(self.doc):
                                page = self.doc[page_index]
                                rate_rect = fitz.Rect(rate_bbox)
                                
                                # 获取税率文本的详细信息
                                text_dict = page.get_text("dict", clip=rate_rect)
                                
                                logger.info(f"=" * 70)
                                logger.info(f"📊 商品{line_no}的税率文本分析:")
                                logger.info(f"   提供的rate_bbox: [{rate_bbox[0]:.2f}, {rate_bbox[1]:.2f}, {rate_bbox[2]:.2f}, {rate_bbox[3]:.2f}]")
                                
                                # 分析所有文本块
                                if text_dict and 'blocks' in text_dict:
                                    for blk_idx, blk in enumerate(text_dict['blocks']):
                                        for ln_idx, ln in enumerate(blk.get('lines', [])):
                                            for sp_idx, sp in enumerate(ln.get('spans', [])):
                                                span_text = sp.get('text', '').strip()
                                                span_bbox = sp.get('bbox', [])
                                                span_size = sp.get('size', 0)
                                                
                                                if span_text:  # 只显示有内容的span
                                                    logger.info(f"   实际文本span: '{span_text}'")
                                                    logger.info(f"   实际span bbox: [{span_bbox[0]:.2f}, {span_bbox[1]:.2f}, {span_bbox[2]:.2f}, {span_bbox[3]:.2f}]")
                                                    logger.info(f"   字号: {span_size:.2f}pt")
                                                    logger.info(f"   ⚠️  bbox顶部Y与span顶部Y的差异: {span_bbox[1] - rate_bbox[1]:.2f}px")
                                                    
                                                    # 使用实际span的Y0作为对齐目标（去除空白）
                                                    actual_rate_y0 = span_bbox[1]
                                                    items_rate_y0[line_no] = actual_rate_y0
                                                    logger.info(f"   ✓ 使用实际span顶部Y作为对齐目标: {actual_rate_y0:.2f}")
                                                    break
                                            else:
                                                continue
                                            break
                                        else:
                                            continue
                                        break
                                else:
                                    # 如果无法读取span，使用原始bbox
                                    logger.warning(f"   ⚠️  无法读取税率文本详细信息，使用rate_bbox顶部Y: {rate_top_y:.2f}")
                                    items_rate_y0[line_no] = rate_top_y
                                
                                logger.info(f"=" * 70)
                        except Exception as e:
                            logger.warning(f"分析税率文本时出错: {e}，使用原始bbox Y坐标")
                            items_rate_y0[line_no] = rate_top_y
            
            for mod in modifications_applied:
                try:
                    mod_type = mod.get('type', 'unknown')
                    page_num = mod.get('page', 1)
                    rect_list = mod.get('rect', [])
                    line_no = mod.get('line_no', 'unknown')
                    original_is_bold = mod.get('original_is_bold', True)  # 获取原始粗体属性，默认True
                    skip_alignment = mod.get('skip_alignment', False)  # 是否跳过位置调整
                    
                    # ⭐ 跳过total_value和total_value_invoice类型的位置调整（保持原位置）
                    if skip_alignment or mod_type in ['total_value', 'total_value_invoice']:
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
                    
                    # ⭐ 第二步：获取该商品的税率顶部Y坐标作为对齐目标
                    target_rate_y0 = items_rate_y0.get(line_no)
                    if target_rate_y0 is not None:
                        logger.info(f"调整{mod_type} {line_no}: 将顶部Y对齐到税率顶部Y={target_rate_y0:.2f}")
                    else:
                        logger.debug(f"调整{mod_type} {line_no}: 未提供税率Y坐标，保持原Y坐标")
                    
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
                    
                    # ⭐ 第三步：执行右对齐调整（同时传递税率顶部Y坐标进行Y轴对齐）
                    result = self._realign_text_to_margin(
                        page, rect, current_text, current_fmt, 
                        target_margin, mod_type, line_no, 
                        original_is_bold, target_rate_y0
                    )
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

    def _realign_text_to_margin(self, page: fitz.Page, rect: fitz.Rect, text: str, fmt: Dict, target_margin: float, mod_type: str, line_no: str, original_is_bold: bool = True, target_rate_y0: Optional[float] = None) -> Dict:
        """
        将文本重新对齐到指定边距，同时调整Y轴与税率对齐
        
        Args:
            target_rate_y0: 税率文本的顶部Y坐标，如果提供则将金额/税费的顶部Y调整为此值
        """
        try:
            # ⭐ 记录修改前的原始坐标
            original_rect = [rect.x0, rect.y0, rect.x1, rect.y1]
            logger.info(f"=" * 60)
            logger.info(f"[{mod_type}] {line_no} 开始位置调整")
            logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
            logger.info(f"   原始文本: '{text.strip()}'")
            logger.info(f"=" * 60)
            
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
            
            # ⭐ Y轴对齐核心逻辑：将金额/税费的顶部Y调整为税率的顶部Y
            current_top_y = rect.y0     # 当前文本的顶部Y
            current_bottom_y = rect.y1  # 当前文本的底部Y
            text_height = current_bottom_y - current_top_y  # 文本高度（保持不变）
            
            if target_rate_y0 is not None:
                # 提供了税率顶部Y坐标，进行Y轴对齐
                y_offset = target_rate_y0 - current_top_y  # 计算需要移动的距离
                
                # 调整后的Y坐标
                new_top_y = target_rate_y0  # 新顶部Y = 税率顶部Y
                new_bottom_y = target_rate_y0 + text_height  # 新底部Y = 新顶部Y + 原文本高度
                
                # 同步调整baseline_y
                baseline_y += y_offset
                
                logger.info(f"✓ [{mod_type}] {line_no} Y轴对齐到税率:")
                logger.info(f"   原顶部Y: {current_top_y:.2f} -> 新顶部Y: {new_top_y:.2f} (税率顶部)")
                logger.info(f"   原底部Y: {current_bottom_y:.2f} -> 新底部Y: {new_bottom_y:.2f}")
                logger.info(f"   Y轴偏移: {y_offset:+.2f}px | 文本高度: {text_height:.2f}px")
            else:
                # 未提供税率Y坐标，保持原Y坐标
                new_top_y = current_top_y
                new_bottom_y = current_bottom_y
                logger.debug(f"[{mod_type}] {line_no} 未提供税率Y坐标，保持原Y坐标")
            
            new_insert_point = fitz.Point(right_aligned_x, baseline_y)
            
            logger.info(f"[{mod_type}] {line_no} 右对齐计算:")
            logger.info(f"  文本: '{clean_text}' | 字号: {fontsize:.1f}pt | 宽度: {text_width:.2f}px")
            logger.info(f"  边框位置: {cell_right_edge:.2f}px | 目标边距: {target_margin}px")
            logger.info(f"  计算位置: {cell_right_edge:.2f} - {target_margin} - {text_width:.2f} = {right_aligned_x:.2f}")
            logger.info(f"  最终坐标: X={right_aligned_x:.2f}, baseline_y={baseline_y:.2f}, Y=[{new_top_y:.2f}, {new_bottom_y:.2f}]")
            
            # 清除当前文本（使用安全边距）
            clear_rect = self._create_safe_rect(rect, margin=1.0)
            page.add_redact_annot(clear_rect, fill=(1, 1, 1))
            page.apply_redactions()
            logger.debug(f"已清除原文本区域: {clear_rect}")
            
            # 在新位置写入文本，优先使用原始字体逻辑
            color = fmt.get('color', 0)
            
            # 创建临时格式用于写入（使用调整后的Y坐标）
            temp_fmt = dict(fmt)
            temp_fmt['baseline_y'] = baseline_y
            temp_fmt['original_bbox'] = [right_aligned_x, new_top_y, right_aligned_x + text_width, new_bottom_y]
            temp_fmt['flags'] = flags  # 使用正确的粗体标志
            
            # 先尝试原始字体候选 (使用清洁文本，使用调整后的Y坐标)
            temp_rect = fitz.Rect(right_aligned_x, new_top_y, right_aligned_x + text_width, new_bottom_y)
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
                    # 使用原始文本的实际高度，强制6和8适配（使用缓存字体对象）
                    font_obj = self._get_or_create_font(fontfile_path)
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
            
            # ⭐ 无痕写入：直接使用原始格式在计算好的位置写入
            logger.info(f"✓ [{mod_type}] {line_no} 文本写入完成")
            
            # 计算最终的矩形范围（使用调整后的Y坐标）
            final_text_width = text_width
            final_rect = [right_aligned_x, new_top_y, right_aligned_x + final_text_width, new_bottom_y]
            
            # ⭐ 打印最终修改完成后的坐标
            logger.info(f"=" * 60)
            logger.info(f"[{mod_type}] {line_no} 位置调整完成总结")
            logger.info(f"📍 修改前原始坐标: [{original_rect[0]:.2f}, {original_rect[1]:.2f}, {original_rect[2]:.2f}, {original_rect[3]:.2f}]")
            logger.info(f"📍 修改后最终坐标: [{final_rect[0]:.2f}, {final_rect[1]:.2f}, {final_rect[2]:.2f}, {final_rect[3]:.2f}]")
            logger.info(f"📊 坐标变化:")
            logger.info(f"   X轴: {original_rect[0]:.2f} -> {final_rect[0]:.2f} (偏移 {final_rect[0] - original_rect[0]:+.2f}px)")
            logger.info(f"   Y轴顶部: {original_rect[1]:.2f} -> {final_rect[1]:.2f} (偏移 {final_rect[1] - original_rect[1]:+.2f}px)")
            logger.info(f"   Y轴底部: {original_rect[3]:.2f} -> {final_rect[3]:.2f} (偏移 {final_rect[3] - original_rect[3]:+.2f}px)")
            logger.info(f"   计算右边距: {cell_right_edge - final_rect[2]:.2f}px (目标: {target_margin}px)")
            if target_rate_y0 is not None:
                logger.info(f"   Y轴已对齐到税率顶部Y: {target_rate_y0:.2f}")
            logger.info(f"=" * 60)
            
            return {
                'success': True,
                'new_rect': final_rect,
                'new_position': [right_aligned_x, baseline_y],
                'actual_margin': cell_right_edge - final_rect[2],
                'text_width': final_text_width,
                'correction_applied': False,  # 无二次修正
                'y_aligned': target_rate_y0 is not None,
                'aligned_to_rate_y': target_rate_y0
            }
            
        except Exception as e:
            logger.error(f"文本位置调整失败: {e}")
            return {
                'success': False,
                'error': str(e)
            }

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

    def _write_text_with_arial_bold(self, page: fitz.Page, rect: fitz.Rect, text: str, fmt: Dict) -> bool:
        """使用Arial Bold字体写入文本（用于总金额和总Duty）"""
        try:
            fontsize = float(fmt.get('fontsize', 8.0))
            color = fmt.get('color', 0)
            
            # 使用原始位置
            insert_point = self._get_insert_point_from_format(fmt)
            
            # ⭐ 优先使用本地fonts文件夹中的字体
            current_dir = get_base_dir()
            local_arial_path = os.path.join(current_dir, 'fonts', 'arialbd.ttf')
            
            # Arial Bold字体路径候选列表（按优先级）
            arial_bold_paths = [
                local_arial_path,                                      # 本地fonts文件夹 ⭐ 最高优先级
                "/www/wwwroot/PDF-Modifer/MVP/fonts/arialbd.ttf",     # 服务器环境
                "/app/fonts/arialbd.ttf",                             # 容器环境
                "fonts/arialbd.ttf"                                    # 相对路径
            ]
            
            fontfile_path = None
            for path in arial_bold_paths:
                if os.path.exists(path):
                    fontfile_path = path
                    logger.info(f"找到Arial Bold字体: {path}")
                    break
            
            if not fontfile_path:
                logger.warning(f"未找到Arial Bold字体文件，尝试的路径: {arial_bold_paths}")
                return False
            
            try:
                # 使用原始文本的实际高度（使用缓存字体对象）
                font_obj = self._get_or_create_font(fontfile_path)
                tw = fitz.TextWriter(page.rect)
                
                # 获取原始文本的实际高度
                original_bbox = fmt.get('original_bbox')
                if original_bbox and len(original_bbox) >= 4:
                    original_height = original_bbox[3] - original_bbox[1]
                    top_y = insert_point.y - original_height
                    logger.debug(f"使用原始文本高度: {original_height:.2f}px")
                else:
                    # 使用标准数字高度
                    original_height = fontsize * 0.7
                    top_y = insert_point.y - original_height
                    logger.debug(f"使用标准数字高度: {original_height:.2f}px")
                
                # 创建固定高度的文本框
                text_bbox = fitz.Rect(
                    insert_point.x,
                    top_y,
                    insert_point.x + len(text) * fontsize * 2,
                    top_y + original_height
                )
                
                # 使用fill_textbox
                overflow = tw.fill_textbox(
                    text_bbox,
                    text,
                    font=font_obj,
                    fontsize=fontsize,
                    align=fitz.TEXT_ALIGN_LEFT,
                    warn=False
                )
                
                # 检查溢出
                has_overflow = False
                try:
                    has_overflow = (isinstance(overflow, (int, float)) and overflow > 0)
                except:
                    has_overflow = False
                
                if has_overflow:
                    logger.warning(f"文本框宽度溢出: {overflow}字符，扩展宽度")
                    tw = fitz.TextWriter(page.rect)
                    text_bbox = fitz.Rect(
                        insert_point.x,
                        top_y,
                        insert_point.x + len(text) * fontsize * 3,
                        top_y + original_height
                    )
                    tw.fill_textbox(text_bbox, text, font=font_obj, fontsize=fontsize, align=0, warn=False)
                
                # 写入页面
                tw.write_text(page, color=color, morph=None)
                
                logger.info(f"✓ 成功使用Arial Bold字体写入: '{text}' (字号={fontsize:.1f}pt)")
                return True
                
            except Exception as e:
                logger.error(f"✗ Arial Bold写入失败: {e}")
                return False
            
        except Exception as e:
            logger.error(f"Arial Bold写入过程出错: {e}")
            return False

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
                # ⭐ 使用简单的append模式（不使用fill_textbox，使用缓存字体对象）
                font_obj = self._get_or_create_font(fontfile_path)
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
                # ⭐ 改进方案：使用原始文本的实际高度，强制6和8适配（使用缓存字体对象）
                font_obj = self._get_or_create_font(fontfile_path)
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
            # 使用原始文本的实际高度，强制6和8适配（使用缓存字体对象）
            font_obj = self._get_or_create_font(fontfile_path)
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

    def _process_mpf_for_item(self, item: Dict, new_amount: str, page_hint: Optional[int] = None) -> Dict:
        """
        处理单个商品的 Merchandise Processing Fee (MPF) 修改
        
        Args:
            item: 商品项数据
            new_amount: 商品的新金额
            page_hint: 页面提示（1-based）
            
        Returns:
            处理结果字典 {'success': bool, 'message': str, 'modification': dict}
        """
        line_no = str(item.get('line_no', '')).strip()
        pos_info = item.get('position_info', {}) or {}
        item_name_bbox = pos_info.get('item_name_bbox', [])
        
        if not item_name_bbox or len(item_name_bbox) < 4:
            return {'success': False, 'message': '缺少品名坐标'}
        
        # 解析商品金额
        try:
            amount_val = float(new_amount.replace(',', ''))
        except Exception as e:
            return {'success': False, 'message': f'无法解析金额: {e}'}
        
        # ==================== 第一步：确定品名实际所在的页面 ====================
        # 从解析器获取行号所在页面和Y坐标
        line_no_page = pos_info.get('page_num', page_hint or 1)  # 行号所在页面（1-based）
        line_no_y = pos_info.get('line_no_y')  # 行号的Y坐标
        
        # 品名坐标
        item_name_x = float(item_name_bbox[0])
        item_name_y = float(item_name_bbox[1])  # 品名的Y坐标
        
        # 确定品名的实际页面（0-based）
        if line_no_y is not None:
            # 对比行号和品名的Y坐标
            # 在PDF坐标系中，Y轴从下往上递增（原点在左下角）
            # 如果品名Y < 行号Y，说明品名在视觉下方，跨页到下一页
            # 如果品名Y > 行号Y，说明品名在视觉上方或同一行，在同一页
            if item_name_y < line_no_y:
                # 品名Y坐标更小，说明品名视觉上在行号下方，跨到下一页
                item_page = line_no_page  # line_no_page是1-based，下一页就是line_no_page（转0-based就是line_no_page-1+1）
                logger.info(f"商品{line_no}: 品名Y({item_name_y:.2f}) < 行号Y({line_no_y:.2f})，品名跨页到第{item_page + 1}页")
            else:
                # 品名Y坐标更大或相等，说明品名在同一页
                item_page = line_no_page - 1  # 转为0-based
                logger.info(f"商品{line_no}: 品名Y({item_name_y:.2f}) >= 行号Y({line_no_y:.2f})，品名在同一页（第{item_page + 1}页）")
        else:
            # 如果没有行号Y坐标，使用原来的逻辑
            item_page = line_no_page - 1  # 转为0-based
            logger.warning(f"商品{line_no}: 未获取到行号Y坐标，使用默认页面（第{item_page + 1}页）")
        
        logger.info(f"商品{line_no}: 品名坐标 X={item_name_x:.2f}, Y={item_name_y:.2f}, 确定页面索引={item_page}（0-based，即第{item_page + 1}页）")
        
        # 搜索 "Merchandise Processing Fee" 文本
        mpf_text_target = "Merchandise Processing Fee"
        mpf_found = None
        is_cross_page = False
        
        # 定义合理的搜索范围
        # Y轴：从品名下方10px开始，搜索到品名+60px（避免搜索到下一个商品）
        search_y_start = item_name_y + 10.0
        search_y_end = item_name_y + 60.0
        # X轴：品名X坐标-10px 到 页面中部（避免搜索到其他列）
        search_x_min = max(0, item_name_x - 10.0)
        search_x_max = 400.0  # 限制在页面左侧区域
        
        # 第一步：尝试在同页搜索
        logger.info(f"商品{line_no}: 在同页搜索MPF，X范围: [{search_x_min:.2f}, {search_x_max:.2f}], Y范围: [{search_y_start:.2f}, {search_y_end:.2f}]")
        mpf_found = self._search_mpf_text(item_page, search_x_min, search_x_max, search_y_start, search_y_end, mpf_text_target)
        
        if not mpf_found:
            # 第二步：跨页搜索
            next_page = item_page + 1
            if next_page < len(self.doc):
                logger.info(f"商品{line_no}: 同页未找到MPF，尝试跨页搜索（第{next_page + 1}页，X范围: [{search_x_min:.2f}, {search_x_max:.2f}], Y范围: [100, 340]）")
                mpf_found = self._search_mpf_text(next_page, search_x_min, search_x_max, 100.0, 340.0, mpf_text_target)
                is_cross_page = True
            else:
                logger.warning(f"商品{line_no}: 没有下一页可搜索")
        
        if not mpf_found:
            return {'success': False, 'message': 'MPF文本未找到'}
        
        logger.info(f"商品{line_no}: 找到MPF文本 - {'跨页' if is_cross_page else '同页'}, 坐标: {mpf_found['bbox']}")
        
        # 在MPF同一行或下方区域搜索税率和金额
        mpf_page = mpf_found['page']
        mpf_bbox = mpf_found['bbox']
        mpf_y = float(mpf_bbox[1])
        mpf_x_max = float(mpf_bbox[2])  # MPF文本的右边界
        
        # 扩大搜索范围：Y轴从MPF文本开始到下方30px，X轴从MPF右边到页面右侧
        search_y_min = mpf_y - 5.0  # 稍微往上一点
        search_y_max = mpf_y + 30.0  # 往下30px，覆盖可能在下一行的税率和金额
        search_x_min = mpf_x_max - 10.0  # 从MPF右边开始（稍微往左一点）
        
        logger.info(f"商品{line_no}: 搜索MPF税率和金额，X范围: [{search_x_min:.2f}, 页面右侧], Y范围: [{search_y_min:.2f}, {search_y_max:.2f}]")
        
        rate_info = self._find_mpf_rate_and_amount(mpf_page, search_x_min, search_y_min, search_y_max)
        
        if not rate_info or not rate_info.get('rate_value') or not rate_info.get('fee_bbox'):
            return {'success': False, 'message': 'MPF税率或金额坐标未找到'}
        
        # 计算新的MPF金额（注意：0.3464%需要除以100）
        mpf_rate = rate_info['rate_value']
        # 如果税率是小数形式(0.3464)，需要再除以100转换为百分比计算
        # 0.3464% = 0.003464
        if mpf_rate > 0.01:  # 如果税率>1%，说明是0.3464而不是0.003464
            mpf_rate_percent = mpf_rate / 100.0
        else:
            mpf_rate_percent = mpf_rate
        
        new_mpf = f"{amount_val * mpf_rate_percent:.2f}"
        
        logger.info(f"商品{line_no}: MPF计算 - {amount_val} × {mpf_rate_percent} ({mpf_rate}%) = {new_mpf}")
        
        # 修改MPF金额
        fee_bbox = rate_info['fee_bbox']
        rect = fitz.Rect(fee_bbox)
        page = self.doc[mpf_page]
        
        fmt = self._get_text_format_at_rect(page, rect)
        
        # 尝试内容流替换
        success = self._replace_text_in_content_stream(page, rect, new_mpf, fmt)
        
        if not success:
            # 回退到清除+重写
            logger.warning(f"商品{line_no}: MPF内容流替换失败，使用传统方案")
            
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
            else:
                clear_rect = self._create_safe_rect(rect, margin=1.0)
            
            page.add_redact_annot(clear_rect, fill=(1, 1, 1))
            page.apply_redactions()
            
            # 写入新MPF金额（使用简单模式）
            success = self._write_text_simple(page, rect, new_mpf, fmt)
            if not success:
                success = self._try_write_with_original_font(page, rect, new_mpf, fmt)
                if not success:
                    self._write_text_with_format(page, rect, new_mpf, fmt)
        
        logger.info(f"商品{line_no}: MPF金额已替换为 '{new_mpf}' 在坐标 {fee_bbox}")
        
        return {
            'success': True,
            'message': f'MPF修改成功: {new_mpf}',
            'modification': {
                'type': 'mpf',
                'line_no': line_no,
                'page': mpf_page + 1,
                'rect': fee_bbox,
                'rate': f"{mpf_rate * 100:.2f}%" if mpf_rate <= 1 else f"{mpf_rate:.2f}%",
                'original_is_bold': bool(fmt.get('flags', 0) & 16)
            }
        }

    def _search_mpf_text(self, page_index: int, x_min: float, x_max: float, y_min: float, y_max: float, target_text: str) -> Optional[Dict]:
        """
        在指定页面和范围内搜索MPF文本
        
        Args:
            page_index: 页面索引（0-based）
            x_min: X轴最小值
            x_max: X轴最大值
            y_min: Y轴最小值
            y_max: Y轴最大值
            target_text: 目标文本
            
        Returns:
            {'bbox': [x0, y0, x1, y1], 'page': page_index} 或 None
        """
        if page_index < 0 or page_index >= len(self.doc):
            return None
        
        page = self.doc[page_index]
        search_rect = fitz.Rect(x_min, y_min, x_max, y_max)
        
        # 获取区域内的文本
        text_dict = page.get_text("dict", clip=search_rect)
        
        target_lower = target_text.lower()
        
        for blk in text_dict.get('blocks', []):
            if blk.get('type') != 0:  # 只处理文本块
                continue
            
            for line in blk.get('lines', []):
                # 收集同一行的所有文本
                line_text = ''.join(span.get('text', '') for span in line.get('spans', []))
                
                if target_lower in line_text.lower():
                    # 找到匹配，返回整行的bbox
                    line_bbox = line.get('bbox')
                    if line_bbox:
                        logger.debug(f"找到MPF文本: '{line_text}' 在坐标 {line_bbox}")
                        return {'bbox': line_bbox, 'page': page_index, 'text': line_text}
        
        return None

    def _find_mpf_rate_and_amount(self, page_index: int, x_min: float, y_min: float, y_max: float) -> Optional[Dict]:
        """
        在MPF右侧区域搜索税率和金额
        
        ⚠️ 关键：只查找MPF专用税率 0.3464% (34.64%)，金额必须与该税率在同一行
        
        Args:
            page_index: 页面索引（0-based）
            x_min: X轴最小值（MPF文本右侧）
            y_min: Y轴最小值
            y_max: Y轴最大值
            
        Returns:
            {'rate_value': float, 'rate_bbox': [...], 'fee_bbox': [...]} 或 None
        """
        import re
        
        page = self.doc[page_index]
        
        # 搜索区域：MPF右侧到页面右边，Y轴范围
        search_rect = fitz.Rect(x_min, y_min, page.rect.width, y_max)
        text_dict = page.get_text("dict", clip=search_rect)
        
        # 匹配模式
        percent_pat = re.compile(r"^\d{1,3}(?:\.\d+)?%$")
        money_pat = re.compile(r"^\d{1,4}(?:,\d{3})*\.\d{2}$|^\d{1,5}(?:\.\d{2})?$")  # 允许没有小数点的整数
        
        # MPF专用税率：0.3464 (34.64%)
        MPF_RATE_TARGET = 0.3464
        MPF_RATE_TOLERANCE = 0.0001  # 允许的误差范围
        
        rate_value = None
        rate_bbox = None
        rate_y = None
        all_rates = []  # 收集所有找到的税率
        fee_candidates = []  # 存储所有可能的金额候选
        
        for blk in text_dict.get('blocks', []):
            if blk.get('type') != 0:
                continue
            
            for line in blk.get('lines', []):
                for span in line.get('spans', []):
                    text = span.get('text', '').strip()
                    bbox = span.get('bbox')
                    
                    if not text:
                        continue
                    
                    if percent_pat.match(text):
                        # 找到税率，解析并记录
                        parsed_rate = self._parse_rate(text)
                        if parsed_rate is not None:
                            all_rates.append({
                                'text': text,
                                'value': parsed_rate,
                                'bbox': bbox,
                                'y': float(bbox[1])
                            })
                            logger.debug(f"找到税率候选: {text} ({parsed_rate}) 在坐标 {bbox}")
                    
                    elif money_pat.match(text):
                        # 找到金额（收集所有候选，记录Y坐标）
                        fee_candidates.append({
                            'text': text, 
                            'bbox': bbox, 
                            'x': float(bbox[0]),
                            'y': float(bbox[1])
                        })
                        logger.debug(f"找到金额候选: {text} 在坐标 {bbox}")
        
        # 第一步：找到MPF专用税率 0.3464%
        mpf_rate = None
        for rate in all_rates:
            if abs(rate['value'] - MPF_RATE_TARGET) < MPF_RATE_TOLERANCE:
                mpf_rate = rate
                rate_value = rate['value']
                rate_bbox = rate['bbox']
                rate_y = rate['y']
                logger.info(f"✓ 找到MPF专用税率: {rate['text']} ({rate['value']}) 在坐标 {rate['bbox']}")
                break
        
        if mpf_rate is None:
            rates_str = ', '.join(["{} ({})".format(r['text'], r['value']) for r in all_rates])
            logger.warning(f"未找到MPF专用税率0.3464%，找到的税率: {rates_str}")
            return None
        
        # 第二步：找到与MPF税率在同一行的金额（Y轴容差±5pt）
        y_tolerance = 5.0
        same_line_fees = [
            c for c in fee_candidates 
            if abs(c['y'] - rate_y) <= y_tolerance
        ]
        
        if not same_line_fees:
            fees_str = ', '.join(["{} (Y={:.2f})".format(c['text'], c['y']) for c in fee_candidates])
            logger.warning(f"未找到与MPF税率(Y={rate_y:.2f})同一行的金额，候选金额Y坐标: {fees_str}")
            return None
        
        # 第三步：在同一行的金额中，选择最右侧的（通常是最终金额列）
        fee_bbox = max(same_line_fees, key=lambda c: c['x'])['bbox']
        logger.info(f"✓ 在税率同一行找到{len(same_line_fees)}个金额候选，选择最右侧的: {fee_bbox}")
        
        return {
            'rate_value': rate_value,
            'rate_bbox': rate_bbox,
            'fee_bbox': fee_bbox
        }

    # =============== 字体解析 / 兼容映射 ===============
    def _resolve_carlito_font_path(self, is_bold: bool) -> Optional[str]:
        """返回Calibri字体路径，优先使用本地fonts文件夹"""
        try:
            here = get_base_dir()
            local_fonts = os.path.join(here, 'fonts')  # 本地fonts文件夹
            project_fonts = os.path.abspath(os.path.join(here, '..', 'fonts'))
        except Exception:
            here = os.getcwd()
            local_fonts = os.path.join(here, 'fonts')
            project_fonts = None

        candidates = []
        
        # ⭐ 最高优先级：本地fonts文件夹（当前目录下的fonts）
        candidates.extend([
            os.path.join(local_fonts, "calibrib.ttf") if is_bold else os.path.join(local_fonts, "calibri.ttf"),
        ])
        
        # 次优先级：容器内上传的Calibri字体文件
        candidates.extend([
            "/app/fonts/calibrib.ttf" if is_bold else "/app/fonts/calibri.ttf",
        ])
        
        # 第三优先级：项目fonts目录
        if project_fonts:
            candidates.extend([
                os.path.join(project_fonts, "calibrib.ttf") if is_bold else os.path.join(project_fonts, "calibri.ttf"),
            ])
        
        # 备用路径1：服务器环境
        candidates.extend([
            "/www/wwwroot/PDF-Modifer/MVP/fonts/calibrib.ttf" if is_bold else "/www/wwwroot/PDF-Modifer/MVP/fonts/calibri.ttf",
        ])
        
        # 备用路径2：如果没有regular，使用bold
        if not is_bold:
            candidates.extend([
                os.path.join(local_fonts, "calibrib.ttf"),  # 本地bold字体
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
