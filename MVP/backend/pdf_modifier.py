#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF修改器 - 通用报税单PDF修改功能
基于原始脚本重构，支持动态修改商品金额和相关计算
"""

import pymupdf as fitz
import os
import re
from typing import Dict, List, Optional, Tuple

class TaxFormModifier:
    """报税单PDF修改器"""
    
    def __init__(self):
        self.fonts = None
        self.page1 = None
        self.page2 = None
        
    def modify_pdf(self, input_path: str, modifications: Dict, output_path: str) -> Dict:
        """
        修改PDF文件
        
        Args:
            input_path: 输入PDF文件路径
            modifications: 修改数据，格式为：
                {
                    "items": [
                        {
                            "original_amount": "1758",
                            "new_amount": "1500",
                            "line_no": "001"
                        }
                    ]
                }
            output_path: 输出PDF文件路径
            
        Returns:
            修改结果字典
        """
        try:
            # 打开PDF文件
            doc = fitz.open(input_path)
            print(f"成功打开PDF文件: {input_path}")
            
            self.page1 = doc[0]
            self.page2 = doc[1] if len(doc) > 1 else None
            
            # 加载字体
            self.fonts = self._load_fonts()
            
            # 执行修改
            result = self._apply_modifications(modifications)
            
            if result['success']:
                # 保存修改后的文件
                doc.save(output_path)
                print(f"PDF修改完成，保存至: {output_path}")
                
                result.update({
                    'output_file': output_path,
                    'message': '修改成功'
                })
            
            doc.close()
            return result
            
        except Exception as e:
            print(f"PDF修改失败: {e}")
            return {
                'success': False,
                'message': f'修改失败: {str(e)}',
                'error': str(e)
            }
    
    def _load_fonts(self) -> Dict:
        """加载所需字体"""
        print("加载字体...")
        
        fonts = {
            "calibri": None,
            "calibri_bold": None,
            "arial_bold": None
        }
        
        # 字体路径映射
        font_paths = {
            "calibri": "C:/Windows/Fonts/calibri.ttf",
            "calibri_bold": "C:/Windows/Fonts/calibrib.ttf",
            "arial_bold": "C:/Windows/Fonts/arialbd.ttf"
        }
        
        for font_name, font_path in font_paths.items():
            if os.path.exists(font_path):
                try:
                    fonts[font_name] = fitz.Font(fontfile=font_path)
                    print(f"✅ {font_name}字体加载成功")
                except Exception as e:
                    print(f"❌ {font_name}字体加载失败: {e}")
            else:
                print(f"⚠️ {font_name}字体文件不存在: {font_path}")
        
        return fonts
    
    def _apply_modifications(self, modifications: Dict) -> Dict:
        """应用所有修改"""
        results = {
            'success': True,
            'modifications_applied': [],
            'calculations_updated': [],
            'errors': []
        }
        
        try:
            # 1. 修改商品金额
            if 'items' in modifications:
                item_results = self._modify_item_amounts(modifications['items'])
                results['modifications_applied'].extend(item_results)
            
            # 2. 重新计算相关税费
            tax_results = self._recalculate_taxes(modifications.get('items', []))
            results['calculations_updated'].extend(tax_results)
            
            # 3. 更新总计值
            total_results = self._update_totals(modifications.get('items', []))
            results['calculations_updated'].extend(total_results)
            
            # 4. 确保C573代码完整性
            c573_results = self._ensure_c573_completeness()
            results['modifications_applied'].extend(c573_results)
            
        except Exception as e:
            results['success'] = False
            results['errors'].append(str(e))
        
        return results
    
    def _modify_item_amounts(self, items: List[Dict]) -> List[Dict]:
        """修改商品金额"""
        results = []
        
        # 获取C573的字体格式作为参考
        c573_format = self._get_c573_format()
        
        for item in items:
            original = str(item.get('original_amount', ''))
            new_amount = str(item.get('new_amount', ''))
            line_no = item.get('line_no', '')
            
            if not original or not new_amount:
                continue
                
            print(f"修改商品金额: {original} → {new_amount}")
            
            # 在第一页和第二页查找并替换
            count1 = self._replace_text_with_c573_format(
                self.page1, original, new_amount, c573_format, "第一页"
            )
            
            count2 = 0
            if self.page2:
                count2 = self._replace_text_with_c573_format(
                    self.page2, original, new_amount, c573_format, "第二页"
                )
            
            results.append({
                'type': 'item_amount',
                'line_no': line_no,
                'original': original,
                'new': new_amount,
                'page1_count': count1,
                'page2_count': count2
            })
        
        return results
    
    def _recalculate_taxes(self, items: List[Dict]) -> List[Dict]:
        """重新计算税费（如果提供了税费计算规则）"""
        results = []
        
        # 这里可以根据业务规则计算税费
        # 目前暂时返回空结果，后续可以根据需要扩展
        
        return results
    
    def _update_totals(self, items: List[Dict]) -> List[Dict]:
        """更新总计金额"""
        results = []
        
        if not items:
            return results
        
        # 计算新的总金额
        total_amount = sum(float(item.get('new_amount', 0)) for item in items)
        
        # 查找和更新Total Entered Value
        old_total_patterns = [
            r'US \$(\d{1,4}(?:,\d{3})*(?:\.\d{2})?)',
            r'(\d{1,4}(?:,\d{3})*(?:\.\d{2})?)'
        ]
        
        new_total_value = f"{total_amount:.0f}"
        
        # 尝试更新Total Entered Value
        for pattern in old_total_patterns:
            total_matches = re.finditer(pattern, self.page1.get_text())
            for match in total_matches:
                old_value = match.group(1) if match.groups() else match.group(0)
                
                # 检查是否是合理的总额范围
                try:
                    old_amount = float(old_value.replace(',', ''))
                    if 1000 <= old_amount <= 10000:  # 合理的总额范围
                        count = self._replace_text_with_original_format(
                            self.page1, old_value, new_total_value, "第一页-总计"
                        )
                        if count > 0:
                            results.append({
                                'type': 'total_update',
                                'field': 'Total Entered Value',
                                'original': old_value,
                                'new': new_total_value,
                                'count': count
                            })
                            break
                except ValueError:
                    continue
        
        return results
    
    def _ensure_c573_completeness(self) -> List[Dict]:
        """确保C573代码完整性"""
        results = []
        
        # 检查C573数量
        c573_results = self.page1.search_for("C573")
        current_count = len(c573_results)
        
        print(f"当前C573数量: {current_count}")
        
        # 如果数量不足，可以添加逻辑来补充
        # 这里暂时只记录当前状态
        results.append({
            'type': 'c573_check',
            'current_count': current_count,
            'action': 'verified'
        })
        
        return results
    
    def _get_c573_format(self) -> Dict:
        """获取C573的字体格式作为参考"""
        try:
            c573_results = self.page1.search_for("C573")
            if c573_results:
                first_c573_rect = c573_results[0]
                text_dict = self.page1.get_text("dict", clip=first_c573_rect)
                
                if text_dict and "blocks" in text_dict:
                    for block in text_dict["blocks"]:
                        if "lines" in block:
                            for line in block["lines"]:
                                if "spans" in line:
                                    for span in line["spans"]:
                                        if "C573" in span.get("text", ""):
                                            return {
                                                "fontname": span.get("font", "helv"),
                                                "fontsize": span.get("size", 8.2),
                                                "flags": span.get("flags", 0),
                                                "color": span.get("color", 0)
                                            }
        except Exception as e:
            print(f"获取C573格式失败: {e}")
        
        # 返回默认格式
        return {
            "fontname": "helv",
            "fontsize": 8.2,
            "flags": 16,  # 粗体标志
            "color": 0
        }
    
    def _get_text_format_at_rect(self, page, rect) -> Dict:
        """获取指定区域的文本格式信息"""
        try:
            text_dict = page.get_text("dict", clip=rect)
            
            if text_dict and "blocks" in text_dict:
                for block in text_dict["blocks"]:
                    if "lines" in block:
                        for line in block["lines"]:
                            if "spans" in line:
                                for span in line["spans"]:
                                    return {
                                        "fontname": span.get("font", "helv"),
                                        "fontsize": span.get("size", 8.2),
                                        "flags": span.get("flags", 0),
                                        "color": span.get("color", 0)
                                    }
        except Exception as e:
            print(f"获取文本格式失败: {e}")
        
        return {
            "fontname": "helv",
            "fontsize": 8.2,
            "flags": 0,
            "color": 0
        }
    
    def _replace_text_with_original_format(self, page, old_text: str, new_text: str, page_name: str = "") -> int:
        """使用原始格式替换文本"""
        results = page.search_for(old_text)
        replaced_count = 0
        
        for rect in results:
            # 获取原始文本格式
            original_format = self._get_text_format_at_rect(page, rect)
            
            print(f"在{page_name}找到'{old_text}' - 原始格式: 字体={original_format['fontname']}, 字号={original_format['fontsize']:.1f}")
            
            # 删除旧文本
            page.add_redact_annot(rect, fill=(1, 1, 1))
            page.apply_redactions()
            
            # 插入新文本
            insert_point = fitz.Point(rect.x0, rect.y1 - 1)
            
            try:
                self._insert_text_with_format(page, insert_point, new_text, original_format)
                print(f"✅ 替换成功: '{old_text}' → '{new_text}'")
                replaced_count += 1
                
            except Exception as e:
                print(f"⚠️ 替换失败: {e}")
        
        return replaced_count
    
    def _replace_text_with_c573_format(self, page, old_text: str, new_text: str, c573_format: Dict, page_name: str = "") -> int:
        """使用C573的格式替换文本"""
        results = page.search_for(old_text)
        replaced_count = 0
        
        for rect in results:
            print(f"在{page_name}找到'{old_text}' - 使用C573格式")
            
            # 删除旧文本
            page.add_redact_annot(rect, fill=(1, 1, 1))
            page.apply_redactions()
            
            # 插入新文本
            insert_point = fitz.Point(rect.x0, rect.y1 - 1)
            
            try:
                self._insert_text_with_format(page, insert_point, new_text, c573_format)
                print(f"✅ 替换成功: '{old_text}' → '{new_text}' (C573格式)")
                replaced_count += 1
                
            except Exception as e:
                print(f"⚠️ 替换失败: {e}")
        
        return replaced_count
    
    def _insert_text_with_format(self, page, point: fitz.Point, text: str, format_dict: Dict):
        """使用指定格式插入文本"""
        is_bold = format_dict['flags'] & 16  # 16是粗体标志
        fontsize = format_dict["fontsize"]
        
        # 尝试使用加载的字体
        if is_bold and self.fonts["calibri_bold"]:
            text_writer = fitz.TextWriter(page.rect)
            text_writer.append(point, text, font=self.fonts["calibri_bold"], fontsize=fontsize)
            text_writer.write_text(page)
        elif self.fonts["calibri"]:
            text_writer = fitz.TextWriter(page.rect)
            text_writer.append(point, text, font=self.fonts["calibri"], fontsize=fontsize)
            text_writer.write_text(page)
        else:
            # 备用方案：使用系统字体
            fontname = "helv-bold" if is_bold else "helv"
            page.insert_text(point, text, fontsize=fontsize, fontname=fontname)

def test_modifier():
    """测试PDF修改器"""
    modifier = TaxFormModifier()
    
    # 测试修改数据
    modifications = {
        "items": [
            {
                "original_amount": "1758",
                "new_amount": "1500",
                "line_no": "001"
            },
            {
                "original_amount": "1036", 
                "new_amount": "900",
                "line_no": "002"
            },
            {
                "original_amount": "296",
                "new_amount": "250", 
                "line_no": "003"
            }
        ]
    }
    
    # 执行修改
    result = modifier.modify_pdf("../627a.pdf", modifications, "../outputs/test_modified.pdf")
    
    print("\n=== 修改结果 ===")
    import json
    print(json.dumps(result, indent=2, ensure_ascii=False))
    
    return result

if __name__ == "__main__":
    test_modifier()
