#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PDF解析器 - 提取报税单商品信息
从上传的PDF文件中提取商品的LineNo、名称、金额、税费等信息
"""

import fitz
import re
import json
import time
from typing import List, Dict, Optional, Tuple
from logger_config import get_logger, create_audit_log

class TaxFormParser:
    """报税单PDF解析器"""
    
    def __init__(self):
        self.items = []
        self.parsed_data = {}
        self.logger = get_logger("pdf_parser", "DEBUG")
        self.logger.debug("PDF解析器初始化完成")
        
    def parse_pdf(self, pdf_path: str) -> Dict:
        """
        解析PDF文件，提取商品信息
        
        Args:
            pdf_path: PDF文件路径
            
        Returns:
            解析结果字典，包含商品列表和其他信息
        """
        start_time = time.time()
        self.logger.info(f"开始解析PDF文件: {pdf_path}")
        
        try:
            # 打开PDF文件
            doc = fitz.open(pdf_path)
            file_size = len(doc.tobytes())
            pages_count = len(doc)
            self.logger.info(f"成功打开PDF文件 - 页数: {pages_count}, 大小: {file_size} bytes")

            # 定位商品区域，仅使用 _find_item_name_for_line_number 的结果构建 items
            self.logger.info("定位商品区域并生成基础信息（行号、品名、金额、HS）...")
            item_regions = self._locate_item_regions(doc)

            items = []
            for region in item_regions:
                # 组装 position_info，供修改器直接按坐标无痕替换
                line_no_bbox = region.get("line_no_bbox", [])
                position_info = {
                    "page_num": int(region.get("page", 0)) + 1,
                    "line_no_bbox": line_no_bbox,
                    "line_no_y": line_no_bbox[1] if (line_no_bbox and len(line_no_bbox) >= 4) else None,  # ⭐ 添加行号Y坐标
                    "item_name_bbox": region.get("item_name_bbox", []),
                    "hs_bbox": region.get("hs_code_bbox", []),
                    "amount_bbox": region.get("amount_bbox", []),
                    "amounts": [a.get("bbox", []) for a in region.get("amounts", [])],
                    "taxes": [
                        {"fee_bbox": t.get("fee_bbox", []), "rate": t.get("rate", "")}
                        for t in region.get("taxes", [])
                    ]
                }
                items.append({
                    "line_no": region.get("line_no", ""),
                    "description": region.get("item_name", ""),
                    "amount": region.get("amount", ""),
                    "hs_code": region.get("hs_code", ""),
                    "position_info": position_info
                })

            doc.close()

            # 简化模式：未计算 totals 与 additional_info，置为空对象
            totals = {}
            additional_info = {}
            total_duration = time.time() - start_time
            result = {
                "items": items,
                "totals": totals,
                "additional_info": additional_info,
                "total_items": len(items),
                "success": True,
                "message": f"成功解析{len(items)}个商品",
                "performance": {
                    "total_duration": total_duration,
                    "pages_count": pages_count,
                    "file_size": file_size
                }
            }
            
            self.logger.info(f"PDF解析完成 - 商品: {len(items)}个, 总计: {len(totals)}个, 附加信息: {len(additional_info)}个, 总耗时: {total_duration:.3f}s",
                           extra={
                               "items_count": len(items),
                               "totals_count": len(totals),
                               "additional_info_count": len(additional_info),
                               "total_duration": total_duration,
                               "pages_count": pages_count,
                               "file_size": file_size
                           })
            
            # 创建审计日志
            create_audit_log("pdf_parse_success", None, pdf_path, {
                "items_parsed": len(items),
                "totals_parsed": len(totals),
                "pages_processed": pages_count,
                "total_duration": total_duration
            })
            
            return result
            
        except Exception as e:
            total_duration = time.time() - start_time
            error_msg = str(e)
            
            self.logger.error(f"PDF解析失败: {error_msg}, 耗时: {total_duration:.3f}s",
                            extra={
                                "error_type": type(e).__name__,
                                "total_duration": total_duration,
                                "pdf_path": pdf_path
                            },
                            exc_info=True)
            
            create_audit_log("pdf_parse_error", None, pdf_path, {
                "error": error_msg,
                "error_type": type(e).__name__,
                "total_duration": total_duration
            })
            
            return {
                "items": [],
                "totals": {},
                "additional_info": {},
                "total_items": 0,
                "success": False,
                "message": f"解析失败: {error_msg}",
                "performance": {
                    "total_duration": total_duration
                }
            }
    
    def _locate_item_regions(self, doc) -> List[Dict]:
        """
        第一步：定位每个商品的区域，找到行号和品名
        
        Args:
            doc: PDF文档对象
            
        Returns:
            商品区域列表，每个区域包含行号、品名和位置信息
        """
        self.logger.debug("开始定位商品区域...")
        
        item_regions = []
        line_no_pattern = r'^\d{3}$'  # 匹配三位数行号
        
        # 收集所有页面的文本信息
        all_text_blocks = []
        for page_num, page in enumerate(doc):
            text_dict = page.get_text("dict")
            for block in text_dict.get("blocks", []):
                if "lines" in block:
                    for line in block["lines"]:
                        for span in line["spans"]:
                            text = span.get("text", "").strip()
                            if text:
                                bbox = span["bbox"]
                                all_text_blocks.append({
                                    "text": text,
                                    "bbox": [bbox[0], bbox[1], bbox[2], bbox[3]],
                                    "font": span.get("font", ""),
                                    "size": float(span.get("size", 0)),
                                    "flags": int(span.get("flags", 0)),
                                    "page": page_num
                                })
        
        # 按页面和Y坐标排序
        all_text_blocks.sort(key=lambda x: (x["page"], x["bbox"][1]))
        
        # 查找所有行号
        line_numbers = []
        for block in all_text_blocks:
            if re.match(line_no_pattern, block["text"]):
                # 确保行号在合理的位置（通常在左侧）
                if block["bbox"][0] < 200:  # X坐标小于200，表示在左侧
                    line_numbers.append(block)
                    self.logger.debug(f"找到行号: {block['text']} 在页面 {block['page']+1}, 位置: ({block['bbox'][0]:.1f}, {block['bbox'][1]:.1f})")
        
        # 为每个行号查找对应的商品名称
        for line_no_block in line_numbers:
            region = self._find_item_name_for_line_number(all_text_blocks, line_no_block)
            if region:
                item_regions.append(region)
                self.logger.info(f"定位商品区域 - 行号: {region['line_no']}, 品名: {region['item_name'][:50]}...")
        
        return item_regions
    
    def _find_item_name_for_line_number(self, all_text_blocks: List[Dict], line_no_block: Dict) -> Optional[Dict]:
        """
        为给定的行号查找对应的商品名称
        
        Args:
            all_text_blocks: 所有文本块
            line_no_block: 行号文本块
            
        Returns:
            商品区域信息，包含行号、品名和位置
        """
        line_no = line_no_block["text"]
        print(f"🐛 DEBUG: 正在为行号 {line_no} 查找商品名称...")
        line_no_page = line_no_block["page"]
        line_no_y = line_no_block["bbox"][1]
        line_no_x = line_no_block["bbox"][0]
        
        # 定义商品名称的特征关键词（针对高度缩写的税单格式）
        garment_keywords = [
            # 服装类型 - 完整形式
            "DRESS", "SKIRT", "SKIRTS", "SUIT", "JACKET", "SWEATER", "BLOUSE",
            "TROUSER", "TROUSERS", "TROUS", "PANTS", "SHORTS", "COAT", "VEST",
            # 服装类型 - 缩写形式（根据实际PDF内容）
            "OTWR", "OTRWR", "OUTERWR", "OUTERWEAR", "ANORK", "ANORAK",
            # 人群 - 完整与缩写形式
            "WOMEN", "WOM", "WOMN", "W", "LADIES", "GIRLS", "GRL", "FEMALE", 
            "MEN", "MANS", "MENS", "MALE", "BOYS", "CHILDREN",
            # 材质 - 完整与缩写形式
            "SYNTH", "SYN", "FIB", "FIBER", "WOOL", "WOL", "COTTON", "COT",
            "SILK", "LINEN", "POLYESTER", "NYLON", "RAYON", "ACRYLIC",
            # 工艺描述
            "WOVE", "WOVEN", "KNIT", "KNITTED", "CROCHET",
            # 常见前缀和描述词
            "OTHER", "OTH", "CVRAL", "COVERALL", 
            "GARMENT", "APPAREL", "CLOTHING", "TEXTILE", "FABRIC",
            # 制造描述
            "MADE", "MAN-MADE", "MANMDE", "MAN", "HAIR", "FN", "FINE",
            # 珠宝配饰类
            "JEWELRY", "JEWELLERY", "IMITATION", "ACCESSORY", "ACCESSORIES",
            # 🆕 皮具箱包类
            "LEATHER", "HANDBAGS", "HANDBAG", "BAG", "BAGS", "PURSE", "WALLET",
            # 🆕 家居装饰类
            "PLASTICS", "PLASTIC", "CURTAINS", "CURTAIN", "DRAP", "DRAPES", "DRAPING",
            # 🆕 服装类补充（常见缩写/复数/相关品类）
            "WMNS", "WOMENS", "WOMEN'S", "MENS", "UNISEX", "KIDS", "INFANT", "BABY",
            "SWEATS", "SWEATSHIRT", "SWEATSHIRTS", "HOODIE", "HOODIES", "HOOD",
            "PULLOVER", "PULLOVERS", "CARDIGAN", "CARDIGANS", "KNITWEAR",
            "TOP", "TOPS", "TEE", "TEES", "TSHIRT", "TSHIRTS", "T-SHIRT", "T-SHIRTS",
            "SHIRT", "SHIRTS", "BLOUSON", "BLOUSONS", "COATS", "JACKETS",
            "JEANS", "DENIM", "LEGGINGS", "JOGGER", "JOGGERS", "SWEATPANTS",
            "TRACKSUIT", "TRACKSUITS", "SKORT", "PARKA",
            # 🆕 材质/纤维补充（常见缩写）
            "POLY", "VISCOSE", "VISC", "MODAL", "ELASTANE", "SPANDEX", "LYCRA",
            "PU", "PVC", "POLYAMIDE", "PA",
            # 🆕 皮革/仿皮相关表达
            "FAUX LEATHER", "PU LEATHER", "LEA",
            # 🆕 家居装饰补充
            "DRAPERY", "DRAPERIES",
            # 特殊缩写（根据调试发现的实际内容）
            "BL", "TP", "JK", "DIV", "SK"
        ]
        
        # 在行号附近查找商品名称
        candidate_names = []
        
        # 搜索范围：只向下搜索商品名称（符合PDF文档布局）
        search_y_min = 80     # ⭐ 向下最小距离（避免选到太近的税费条目）
        search_y_max = 145    # 向下最大距离
        search_x_min = line_no_x + 5   # X轴起始位置（行号右侧）
        search_x_max = line_no_x + 220  # X轴右边界
        
        # ---------- PASS 1: 仅同页搜索（原有策略） ----------
        for block in all_text_blocks:
            block_page = block["page"]
            if block_page != line_no_page:
                continue
            
            block_y = block["bbox"][1]
            block_text = block["text"].strip()
            
            # 同页面的原有逻辑：只向下且限定距离
            y_diff = block_y - line_no_y
            if y_diff < 0:  # 向上的跳过
                continue
            if y_diff < search_y_min:  # ⭐ 太近的跳过（可能是税费条目）
                print(f"   ❌ 跳过距离太近: {block_text[:20]}... | Y差距: {y_diff:.1f}")
                continue
            if y_diff > search_y_max:  # 太远的跳过
                print(f"   ❌ 跳过距离太远: {block_text[:20]}... | Y差距: {y_diff:.1f}")
                continue
            
            # X坐标范围检查（在行号右侧）
            block_x = block["bbox"][0]
            if not (search_x_min <= block_x <= search_x_max):
                continue
            
            text = block_text
            
            # 过滤掉明显不是商品名称的文本（放宽标准）
            if len(text) < 6:  # 降低长度要求（从10降到6）
                continue
            if re.match(r'^\d+\.?\d*$', text):  # 纯数字
                continue
            if re.match(r'^C\d+$', text):  # C代码
                continue
            if re.match(r'^\d{4}\.\d{2}', text):  # HS编码
                continue
            # 固定短语排除（关务/备注类）
            text_upper = text.upper()
            if text_upper in ['CN/HK EO 20% DUTY', 'NOT RELATED', 'PRD ANY CTRY,EXC 99030126-']:
                continue
            # ⭐ 排除包含税号格式的文本（如 "9903.01.63"）
            if re.search(r'\b9903\.\d{2}\.\d{2}\b', text):
                continue
            exclusion_phrases = [
                'ARTICLE OF', 'US NTE', 'PRD ANY CTRY', 'RELATIONSHIP',
                'CHGS', 'INVOICE', 'TOTAL', 'ENTERED VALUE', 'COUNTRY', 'PORT', 'DATE',
                'IEEPA', 'RECIP', 'EMERGENCY', 'ECONOMIC POWERS'  # ⭐ 排除税务法规相关关键词
            ]
            if any(phrase in text_upper for phrase in exclusion_phrases):
                continue
            if re.search(r'\bUS\s*NTE\s*\d+\b', text_upper) or re.search(r'\bNTE\s*\d+\b', text_upper):
                continue
            
            # 检查是否包含服装相关关键词（降低要求）
            keyword_count = sum(1 for keyword in garment_keywords if keyword in text_upper)
            is_oth_format = text_upper.startswith("OTH") and len(text_upper) > 15
            
            # 增强匹配：即使没有关键词也可能是商品名称
            has_keywords = keyword_count >= 1 or is_oth_format
            is_long_descriptive = len(text) > 15 and ',' in text
            has_multiple_uppercase = len([w for w in text.split() if w.isupper() and len(w) > 2]) >= 2
            has_commercial_pattern = any(pattern in text_upper for pattern in [
                'MADE', 'STYLE', 'COLLECTION', 'WEAR', 'FABRIC', 'MATERIAL', 'BLEND', 'CASUAL', 'PREMIUM'
            ])
            looks_like_item_description = is_long_descriptive or has_multiple_uppercase or has_commercial_pattern
            
            if has_keywords or looks_like_item_description:
                distance = ((block_x - line_no_x) ** 2 + (block_y - line_no_y) ** 2) ** 0.5
                effective_keyword_count = keyword_count
                if is_oth_format and keyword_count == 0:
                    effective_keyword_count = 1
                match_reason = []
                if has_keywords:
                    match_reason.append("关键词匹配")
                if is_long_descriptive:
                    match_reason.append("长描述")
                if has_multiple_uppercase:
                    match_reason.append("多大写词")
                if has_commercial_pattern:
                    match_reason.append("商业词汇")
                reason_str = "+".join(match_reason) if match_reason else "其他"
                page_info = "同页"
                y_diff_display = block_y - line_no_y
                print(f"   ✅ 找到候选品名: {text[:30]}... | {page_info} | Y差距: {y_diff_display:.1f} | 关键词: {effective_keyword_count} | 匹配: {reason_str}")
                candidate_names.append({
                    "text": text,
                    "keyword_count": effective_keyword_count,
                    "distance": distance,
                    "bbox": block["bbox"],
                    "x": block_x,
                    "y": block_y,
                    "is_oth_format": is_oth_format,
                    "page": block_page if 'block_page' in locals() else line_no_page,
                    "is_cross_page": False
                })

        # ---------- PASS 2: 若同页未命中，再搜索下一页 [170, 300] ----------
        if not candidate_names:
            for block in all_text_blocks:
                block_page = block["page"]
                if block_page != line_no_page + 1:
                    continue
                
                block_y = block["bbox"][1]
                block_text = block["text"].strip()
                
                # 固定窗口：仅在下一页 y ∈ [170, 330]
                if block_y < 170 or block_y > 330:
                    continue
                
                # X坐标范围检查（在行号右侧）
                block_x = block["bbox"][0]
                if not (search_x_min <= block_x <= search_x_max):
                    continue
                
                text = block_text
                
                # 基础过滤
                if len(text) < 6:
                    continue
                if re.match(r'^\d+\.?\d*$', text):
                    continue
                if re.match(r'^C\d+$', text):
                    continue
                if re.match(r'^\d{4}\.\d{2}', text):
                    continue
                # 固定短语排除（关务/备注类）
                text_upper = text.upper()
                if text_upper in ['CN/HK EO 20% DUTY', 'NOT RELATED', 'PRD ANY CTRY,EXC 99030126-']:
                    continue
                # ⭐ 排除包含税号格式的文本（如 "9903.01.63"）
                if re.search(r'\b9903\.\d{2}\.\d{2}\b', text):
                    continue
                exclusion_phrases = [
                    'ARTICLE OF', 'US NTE', 'PRD ANY CTRY', 'RELATIONSHIP',
                    'CHGS', 'INVOICE', 'TOTAL', 'ENTERED VALUE', 'COUNTRY', 'PORT', 'DATE',
                    'IEEPA', 'RECIP', 'EMERGENCY', 'ECONOMIC POWERS'  # ⭐ 排除税务法规相关关键词
                ]
                if any(phrase in text_upper for phrase in exclusion_phrases):
                    continue
                if re.search(r'\bUS\s*NTE\s*\d+\b', text_upper) or re.search(r'\bNTE\s*\d+\b', text_upper):
                    continue
                
                text_upper = text_upper
                keyword_count = sum(1 for keyword in garment_keywords if keyword in text_upper)
                is_oth_format = text_upper.startswith("OTH") and len(text_upper) > 15
                has_keywords = keyword_count >= 1 or is_oth_format
                is_long_descriptive = len(text) > 15 and ',' in text
                has_multiple_uppercase = len([w for w in text.split() if w.isupper() and len(w) > 2]) >= 2
                has_commercial_pattern = any(pattern in text_upper for pattern in [
                    'MADE', 'STYLE', 'COLLECTION', 'WEAR', 'FABRIC', 'MATERIAL', 'BLEND', 'CASUAL', 'PREMIUM'
                ])
                looks_like_item_description = is_long_descriptive or has_multiple_uppercase or has_commercial_pattern
                
                if has_keywords or looks_like_item_description:
                    # 跨页距离用于排序（按统一基准加页高）
                    adjusted_block_y = block_y + 800
                    distance = ((block_x - line_no_x) ** 2 + (adjusted_block_y - line_no_y) ** 2) ** 0.5
                    effective_keyword_count = keyword_count
                    if is_oth_format and keyword_count == 0:
                        effective_keyword_count = 1
                    match_reason = []
                    if has_keywords:
                        match_reason.append("关键词匹配")
                    if is_long_descriptive:
                        match_reason.append("长描述")
                    if has_multiple_uppercase:
                        match_reason.append("多大写词")
                    if has_commercial_pattern:
                        match_reason.append("商业词汇")
                    reason_str = "+".join(match_reason) if match_reason else "其他"
                    page_info = f"第{block_page+1}页"
                    y_diff_display = f"{block_y - line_no_y:.1f}(跨页)"
                    print(f"   ✅ 找到候选品名: {text[:30]}... | {page_info} | Y差距: {y_diff_display} | 关键词: {effective_keyword_count} | 匹配: {reason_str}")
                    candidate_names.append({
                        "text": text,
                        "keyword_count": effective_keyword_count,
                        "distance": distance,
                        "bbox": block["bbox"],
                        "x": block_x,
                        "y": block_y,
                        "is_oth_format": is_oth_format,
                        "page": block_page,
                        "is_cross_page": True
                    })
        
        if not candidate_names:
            self.logger.warning(f"未找到行号 {line_no} 对应的商品名称")
            return None
        
        # 选择最佳匹配：优先关键词数量多的，其次选择距离近的，最后考虑文本长度
        best_match = max(candidate_names, key=lambda x: (x["keyword_count"], -x["distance"], len(x["text"])))
        
        # 🆕 添加调试日志和详细的Y坐标信息（包含跨页信息）
        best_match_y = best_match["y"]
        is_cross_page = best_match.get("is_cross_page", False)
        best_match_page = best_match.get("page", line_no_page)
        
        print(f"\n🔍 行号 {line_no} 搜索结果:")
        print(f"   📍 行号位置: 第{line_no_page+1}页, Y={line_no_y:.1f}")
        print(f"   📍 品名位置: 第{best_match_page+1}页, Y={best_match_y:.1f}")
        if is_cross_page:
            print(f"   🔄 跨页匹配: 商品名称在下一页")
            print(f"   📏 跨页距离: {best_match_y - line_no_y:.1f} (原始Y差距)")
        else:
            print(f"   📏 Y轴距离: {best_match_y - line_no_y:.1f} (正数=向下，负数=向上)")
        print(f"   📝 品名内容: '{best_match['text']}'")
        print(f"   🎯 关键词匹配: {best_match['keyword_count']}个")
        
        self.logger.debug(f"行号 {line_no} 找到 {len(candidate_names)} 个候选商品名称，最佳匹配: '{best_match['text']}' (关键词:{best_match['keyword_count']}, 距离:{best_match['distance']:.1f})")
        
        # 标准化商品名称
        normalized_name = self._normalize_item_name(best_match["text"])
        
        # 🧾 查找海关码（同页、一次完成）：
        # 规则：
        # - 正则：^\d{1,4}\.\d{1,4}\.\d{1,4}$ （三段数字，点分隔，每段1-4位）
        # - X 范围：[品名X, 200]
        # - Y 范围：[品名Y, 品名Y + 10.0]（仅向下）
        hs_code = ""
        hs_bbox = []
        try:
            hs_pattern = r'^\d{1,4}\.\d{1,4}\.\d{1,4}$'
            item_x0 = float(best_match["bbox"][0]) if isinstance(best_match.get("bbox"), (list, tuple)) else 0.0
            item_y0 = float(best_match_y)
            # X 向左放宽 2 个像素，再到 200；Y 仅向下，放宽为 6.0 ~ 14.0，适配更多行距
            x_min_hs, x_max_hs = item_x0 - 2.0, 200.0
            y_min_hs, y_max_hs = item_y0 + 6.0, item_y0 + 15.0
            hs_candidates = []
            for blk in all_text_blocks:
                if blk.get("page", 0) != best_match_page:
                    continue
                bx0 = float(blk["bbox"][0])
                by0 = float(blk["bbox"][1])
                t = blk.get("text", "").strip()
                if not t:
                    continue
                if not (x_min_hs <= bx0 <= x_max_hs and y_min_hs <= by0 <= y_max_hs):
                    continue
                if re.match(hs_pattern, t):
                    # 越靠近品名Y（向下）且越靠近品名X越优先；长度更长优先
                    dy = by0 - item_y0
                    dx = abs(bx0 - item_x0)
                    hs_candidates.append({
                        "text": t,
                        "bbox": blk["bbox"],
                        "dy": dy,
                        "dx": dx,
                        "len": len(t)
                    })
            if hs_candidates:
                hs_candidates.sort(key=lambda c: (c["dy"], c["dx"], -c["len"]))
                hs_pick = hs_candidates[0]
                hs_code = hs_pick["text"]
                hs_bbox = hs_pick["bbox"]
                print(f"   🧾 HS编码: {hs_code} | X∈[{x_min_hs:.1f}, {x_max_hs:.1f}] Y∈[{y_min_hs:.1f}, {y_max_hs:.1f}] | 命中坐标=({float(hs_bbox[0]):.1f}, {float(hs_bbox[1]):.1f})")
            else:
                # Fallback：若第一窗口未命中，进一步放宽到 [y+4.0, y+20.0]
                y_min2, y_max2 = item_y0 + 4.0, item_y0 + 20.0
                hs_candidates2 = []
                for blk in all_text_blocks:
                    if blk.get("page", 0) != best_match_page:
                        continue
                    by0 = float(blk["bbox"][1])
                    bx0 = float(blk["bbox"][0])
                    t2 = blk.get("text", "").strip()
                    if not t2:
                        continue
                    if not (x_min_hs <= bx0 <= x_max_hs and y_min2 <= by0 <= y_max2):
                        continue
                    if re.match(hs_pattern, t2):
                        # 以 11.0 为经验偏移中心
                        center2 = item_y0 + 11.0
                        dy2 = abs(by0 - center2)
                        dx2 = abs(bx0 - item_x0)
                        hs_candidates2.append({
                            "text": t2,
                            "bbox": blk["bbox"],
                            "dy": dy2,
                            "dx": dx2,
                            "y": by0,
                            "len": len(t2)
                        })
                if hs_candidates2:
                    hs_candidates2.sort(key=lambda c: (c["dy"], c["dx"], -c["len"]))
                    hs_pick = hs_candidates2[0]
                    hs_code = hs_pick["text"]
                    hs_bbox = hs_pick["bbox"]
                    print(f"   🧾 HS编码(回退): {hs_code} | X∈[{x_min_hs:.1f}, {x_max_hs:.1f}] Y∈[{y_min2:.1f}, {y_max2:.1f}] | 命中坐标=({float(hs_bbox[0]):.1f}, {float(hs_bbox[1]):.1f})")
                else:
                    # 进一步回退：合并同一行内被拆分的数值碎片（如 6204. / 43. / 4030）
                    def numericish(s: str) -> bool:
                        s = s.strip()
                        return bool(s) and all((c.isdigit() or c == '.') for c in s)

                    # 在更宽的同页窗口内收集碎片并按行聚合
                    y_min3, y_max3 = item_y0 + 2.0, item_y0 + 24.0
                    line_groups = []  # list of {y, spans:[{x,text,bbox}]}
                    # 先收集候选碎片
                    frags = []
                    for blk in all_text_blocks:
                        if blk.get("page", 0) != best_match_page:
                            continue
                        by0 = float(blk["bbox"][1])
                        bx0 = float(blk["bbox"][0])
                        t3 = blk.get("text", "").strip()
                        if not t3:
                            continue
                        if not (x_min_hs <= bx0 <= x_max_hs and y_min3 <= by0 <= y_max3):
                            continue
                        if numericish(t3):
                            frags.append({"y": by0, "x": bx0, "text": t3, "bbox": blk["bbox"]})
                    # 按 y 聚类（容差 1.2）
                    frags.sort(key=lambda s: (s["y"], s["x"]))
                    tol = 1.2
                    for f in frags:
                        if not line_groups or abs(f["y"] - line_groups[-1]["y"]) > tol:
                            line_groups.append({"y": f["y"], "spans": [f]})
                        else:
                            line_groups[-1]["spans"].append(f)
                    # 合并每行的碎片并检测三段式
                    merged_candidates = []
                    for lg in line_groups:
                        spans_sorted = sorted(lg["spans"], key=lambda s: s["x"]) 
                        merged_text = ""; x0_line = None; y0_line = lg["y"]; x1_line = None; y1_line = None
                        for sp in spans_sorted:
                            if x0_line is None:
                                x0_line = float(sp["bbox"][0])
                            x1_line = float(sp["bbox"][2])
                            y1_line = float(sp["bbox"][3])
                            merged_text += sp["text"]
                        merged_text = merged_text.replace(" ", "")
                        if re.match(hs_pattern, merged_text):
                            dy3 = abs(y0_line - (item_y0 + 11.0))
                            dx3 = abs((x0_line or item_x0) - item_x0)
                            merged_candidates.append({
                                "text": merged_text,
                                "bbox": [x0_line or item_x0, y0_line, x1_line or (x0_line or item_x0), y1_line or y0_line],
                                "dy": dy3,
                                "dx": dx3,
                                "len": len(merged_text)
                            })
                    if merged_candidates:
                        merged_candidates.sort(key=lambda c: (c["dy"], c["dx"], -c["len"]))
                        hs_pick = merged_candidates[0]
                        hs_code = hs_pick["text"]
                        hs_bbox = hs_pick["bbox"]
                        print(f"   🧾 HS编码(合并): {hs_code} | X∈[{x_min_hs:.1f}, {x_max_hs:.1f}] Y∈[{y_min3:.1f}, {y_max3:.1f}] | 命中坐标=({float(hs_bbox[0]):.1f}, {float(hs_bbox[1]):.1f})")
                    else:
                        # 跨页回退：在下一页固定 Y 区间 [165, 240] 搜索（适配 004 这类跨页HS）
                        x_min_cp, x_max_cp = x_min_hs, x_max_hs
                        y_min_cp, y_max_cp = 165.0, 240.0
                        hs_candidates3 = []
                        for blk in all_text_blocks:
                            if blk.get("page", 0) != (best_match_page + 1):
                                continue
                            by0 = float(blk["bbox"][1])
                            bx0 = float(blk["bbox"][0])
                            t3 = blk.get("text", "").strip()
                            if not t3:
                                continue
                            if not (x_min_cp <= bx0 <= x_max_cp and y_min_cp <= by0 <= y_max_cp):
                                continue
                            if re.match(hs_pattern, t3):
                                # 以区间中心作为排序参照
                                center_cp = (y_min_cp + y_max_cp) / 2.0
                                dy3 = abs(by0 - center_cp)
                                dx3 = abs(bx0 - item_x0)
                                hs_candidates3.append({
                                    "text": t3,
                                    "bbox": blk["bbox"],
                                    "dy": dy3,
                                    "dx": dx3,
                                    "y": by0,
                                    "len": len(t3)
                                })
                        if hs_candidates3:
                            hs_candidates3.sort(key=lambda c: (c["dy"], c["dx"], -c["len"]))
                            hs_pick = hs_candidates3[0]
                            hs_code = hs_pick["text"]
                            hs_bbox = hs_pick["bbox"]
                            print(f"   🧾 HS编码(跨页): {hs_code} | 第{best_match_page+2}页 X∈[{x_min_cp:.1f}, {x_max_cp:.1f}] Y∈[{y_min_cp:.1f}, {y_max_cp:.1f}] | 命中坐标=({float(hs_bbox[0]):.1f}, {float(hs_bbox[1]):.1f})")
        except Exception as _:
            pass

        # 最终对齐：税费与金额按同一Y行进行一一配对，移除多余税费
        amounts_list = []
        taxes_list = []
        try:
            if amounts_list and taxes_list:
                y_tolerance = 0.2
                # 以金额行的Y作为基准进行配对
                amounts_sorted = sorted(
                    [a for a in amounts_list if a.get("bbox")],
                    key=lambda a: float(a["bbox"][1])
                )
                fees_pool = [t for t in taxes_list if t.get("fee_bbox")]
                used = set()
                paired = []
                for a in amounts_sorted:
                    ay = float(a["bbox"][1])
                    best_idx = -1
                    best_dy = 1e9
                    for idx, t in enumerate(fees_pool):
                        if idx in used:
                            continue
                        fy = float(t["fee_bbox"][1])
                        dy = abs(fy - ay)
                        if dy <= y_tolerance and dy < best_dy:
                            best_dy = dy
                            best_idx = idx
                    if best_idx >= 0:
                        used.add(best_idx)
                        t = fees_pool[best_idx]
                        paired.append({
                            "y": float(t.get("y", ay)),
                            "rate": t.get("rate", ""),
                            "amount": a.get("value", ""),
                            "fee": t.get("fee", ""),
                            "fee_bbox": t.get("fee_bbox", [])
                        })
                taxes_list = paired
        except Exception:
            pass
        
        # 💰 在商品区域内提取金额与税目（金额列=32，税费列=34）
        amount_value = ""
        amount_bbox = []
        amounts_list = []
        taxes_list = []
        try:
            # 计算区域：X ∈ [行号X, 610]；Y ∈ [行号Y-10, HS_Y+10]
            region_x_min = float(line_no_x)
            region_x_max = 610.0
            hs_y_for_region = float(hs_bbox[1]) if hs_bbox else float(best_match_y)
            region_y_min = float(line_no_y) - 10.0
            # ⭐ 扩大Y范围：如果HS在品名附近，金额可能在行号到品名之间
            # 使用更大的下界：max(HS_Y + 10, 品名Y + 20)
            region_y_max = max(hs_y_for_region + 10.0, float(best_match_y) + 20.0)

            # 仅在品名所在页搜索金额与税费
            candidate_pages = {best_match_page}

            # 定位列标记 X：在候选页寻找 "32." 和 "34." 的列号位置
            def find_col_marker_x(pages, marker: str):
                xs = []
                for blk in all_text_blocks:
                    if blk.get("page", -1) in pages:
                        t = str(blk.get("text", "")).strip()
                        if t == marker or t.startswith(marker):
                            xs.append(float(blk["bbox"][0]))
                if xs:
                    xs.sort()
                    return xs[0]
                return None

            col32_x = find_col_marker_x(candidate_pages, "32.")
            col34_x = find_col_marker_x(candidate_pages, "34.")

            # 号码/金额/百分比模式
            money_pat = re.compile(r"^\d{1,4}(?:,\d{3})*\.\d{2}$|^\d{1,5}$")
            percent_pat = re.compile(r"^\d{1,3}(?:\.\d+)?%$")

            # 收集区域内文本
            region_blocks = []
            for blk in all_text_blocks:
                pg = blk.get("page", -1)
                if pg not in candidate_pages:
                    continue
                x0 = float(blk["bbox"][0])
                y0 = float(blk["bbox"][1])
                if not (region_x_min <= x0 <= region_x_max and region_y_min <= y0 <= region_y_max):
                    continue
                txt = str(blk.get("text", "")).strip()
                if not txt:
                    continue
                region_blocks.append({"x": x0, "y": y0, "text": txt, "bbox": blk["bbox"], "page": pg})

            # 金额（列32）：
            # 行号001的专属金额X窗口覆盖
            is_line_001 = str(line_no).strip().zfill(3) == "001"
            amount_x_min = region_x_min
            amount_x_max = region_x_max
            if is_line_001:
                amount_x_min, amount_x_max = 327.0, 408.0
            amt_candidates = []
            for rb in region_blocks:
                # 对001按固定窗口筛选，并忽略列32对齐；其他行保留列32近邻限定
                if is_line_001:
                    if not (amount_x_min <= rb["x"] <= amount_x_max):
                        continue
                    if money_pat.match(rb["text"]):
                        amt_candidates.append(rb)
                else:
                    if col32_x is not None and abs(rb["x"] - col32_x) > 120.0:
                        continue
                    if money_pat.match(rb["text"]):
                        amt_candidates.append(rb)
            if amt_candidates:
                # 按 X 接近列32、Y 靠近品名下方排序
                amt_candidates.sort(key=lambda b: (abs((col32_x or b["x"]) - b["x"]), abs(b["y"] - (line_no_y + 30))))
                amount_value = amt_candidates[0]["text"].replace(",", "")
                amount_bbox = amt_candidates[0]["bbox"]
                # 记录所有金额出现（保持原顺序：按Y升序）
                for c in sorted(amt_candidates, key=lambda b: b["y"]):
                    amounts_list.append({
                        "value": c["text"].replace(",", ""),
                        "bbox": c["bbox"]
                    })

            # 税目（列34）：按行聚类，找出百分比与税费金额
            lines = {}
            y_tol = 2.0
            for rb in region_blocks:
                if col34_x is not None and rb["x"] < (col34_x - 200.0):
                    continue
                # 聚类到最近的行
                y = rb["y"]
                key = None
                for ky in list(lines.keys()):
                    if abs(ky - y) <= y_tol:
                        key = ky
                        break
                if key is None:
                    lines[y] = [rb]
                else:
                    lines[key].append(rb)

            for ky, items in sorted(lines.items(), key=lambda kv: kv[0]):
                rate = None
                fee = None
                rate_bbox = None
                for it in items:
                    t = it["text"]
                    if percent_pat.match(t):
                        rate = t
                        rate_bbox = it.get("bbox")  # 记录税率的坐标
                    elif money_pat.match(t):
                        # 过滤掉列32金额；优先选择更靠右（列34）
                        if col34_x is None or it["x"] >= (col34_x - 20.0):
                            fee = t.replace(",", "")
                if fee or rate:
                    # 捕获税费坐标（优先取金额匹配的 bbox）
                    fee_bbox = None
                    for it in items:
                        if money_pat.match(it["text"]):
                            if col34_x is None or it["x"] >= (col34_x - 20.0):
                                fee_bbox = it.get("bbox")
                    taxes_list.append({
                        "y": float(ky),
                        "rate": rate or "",
                        "amount": amount_value or "",
                        "fee": fee or "",
                        "fee_bbox": fee_bbox or [],
                        "rate_bbox": rate_bbox or []  # 添加税率坐标
                    })

            # ---------- 跨页回退：若当前页未找到金额与税费，则跨页处理 ----------
            if not amounts_list and not taxes_list:
                # Part A: 当前页扩大到页底 [lineY-10, 742]
                partA_pages = {line_no_page}
                col32_x_A = find_col_marker_x(partA_pages, "32.")
                col34_x_A = find_col_marker_x(partA_pages, "34.")
                y_min_A, y_max_A = region_y_min, 742.0
                region_A = []
                for blk in all_text_blocks:
                    if blk.get("page", -1) != line_no_page:
                        continue
                    x0 = float(blk["bbox"][0])
                    y0 = float(blk["bbox"][1])
                    if not (region_x_min <= x0 <= region_x_max and y_min_A <= y0 <= y_max_A):
                        continue
                    txt = str(blk.get("text", "")).strip()
                    if not txt:
                        continue
                    region_A.append({"x": x0, "y": y0, "text": txt, "bbox": blk["bbox"], "page": line_no_page})

                # 金额A
                amt_A = []
                for rb in region_A:
                    if is_line_001:
                        if not (amount_x_min <= rb["x"] <= amount_x_max):
                            continue
                        if money_pat.match(rb["text"]):
                            amt_A.append(rb)
                    else:
                        if col32_x_A is not None and abs(rb["x"] - col32_x_A) > 120.0:
                            continue
                        if money_pat.match(rb["text"]):
                            amt_A.append(rb)
                for c in sorted(amt_A, key=lambda b: b["y"]):
                    amounts_list.append({"value": c["text"].replace(",", ""), "bbox": c["bbox"]})
                if not amount_value and amt_A:
                    amount_value = amt_A[0]["text"].replace(",", "")
                    amount_bbox = amt_A[0]["bbox"]

                # 税费A
                linesA = {}
                for rb in region_A:
                    if col34_x_A is not None and rb["x"] < (col34_x_A - 200.0):
                        continue
                    y = rb["y"]
                    key = None
                    for ky in list(linesA.keys()):
                        if abs(ky - y) <= 2.0:
                            key = ky
                            break
                    if key is None:
                        linesA[y] = [rb]
                    else:
                        linesA[key].append(rb)
                for ky, items in sorted(linesA.items(), key=lambda kv: kv[0]):
                    rate = None
                    fee = None
                    fee_bbox = None
                    rate_bbox = None
                    for it in items:
                        t = it["text"]
                        if percent_pat.match(t):
                            rate = t
                            rate_bbox = it.get("bbox")  # 记录税率坐标
                        elif money_pat.match(t):
                            if col34_x_A is None or it["x"] >= (col34_x_A - 20.0):
                                fee = t.replace(",", "")
                                fee_bbox = it.get("bbox")
                    if fee or rate:
                        taxes_list.append({
                            "y": float(ky),
                            "rate": rate or "",
                            "amount": amount_value or "",
                            "fee": fee or "",
                            "fee_bbox": fee_bbox or [],
                            "rate_bbox": rate_bbox or []  # 添加税率坐标
                        })

                # Part B: 下一页，Y ∈ [165, 下一个行号Y-10]
                next_page = line_no_page + 1
                next_line_text = str(int(line_no) + 1).zfill(3) if str(line_no).isdigit() else None
                next_line_y = None
                if next_line_text is not None:
                    for blk in all_text_blocks:
                        if blk.get("page", -1) == next_page:
                            t = str(blk.get("text", "")).strip()
                            if t == next_line_text:
                                next_line_y = float(blk["bbox"][1])
                                break
                y_min_B = 165.0
                # 若有 HS 坐标，则以上界为 HS_Y + 8.0；否则回退到"下个行号Y-20"或页底
                hs_y_for_B = float(hs_bbox[1]) if hs_bbox else None
                if hs_y_for_B is not None:
                    y_max_B = hs_y_for_B + 8.0
                else:
                    y_max_B = (next_line_y - 20.0) if next_line_y else 742.0

                col32_x_B = find_col_marker_x({next_page}, "32.")
                col34_x_B = find_col_marker_x({next_page}, "34.")

                region_B = []
                for blk in all_text_blocks:
                    if blk.get("page", -1) != next_page:
                        continue
                    x0 = float(blk["bbox"][0])
                    y0 = float(blk["bbox"][1])
                    if not (region_x_min <= x0 <= region_x_max and y_min_B <= y0 <= y_max_B):
                        continue
                    txt = str(blk.get("text", "")).strip()
                    if not txt:
                        continue
                    region_B.append({"x": x0, "y": y0, "text": txt, "bbox": blk["bbox"], "page": next_page})

                # 金额B
                amt_B = []
                for rb in region_B:
                    if is_line_001:
                        if not (amount_x_min <= rb["x"] <= amount_x_max):
                            continue
                        if money_pat.match(rb["text"]):
                            amt_B.append(rb)
                    else:
                        if col32_x_B is not None and abs(rb["x"] - col32_x_B) > 120.0:
                            continue
                        if money_pat.match(rb["text"]):
                            amt_B.append(rb)
                for c in sorted(amt_B, key=lambda b: b["y"]):
                    amounts_list.append({"value": c["text"].replace(",", ""), "bbox": c["bbox"]})
                if not amount_value and amt_B:
                    amount_value = amt_B[0]["text"].replace(",", "")
                    amount_bbox = amt_B[0]["bbox"]

                # 税费B
                linesB = {}
                for rb in region_B:
                    if col34_x_B is not None and rb["x"] < (col34_x_B - 200.0):
                        continue
                    y = rb["y"]
                    key = None
                    for ky in list(linesB.keys()):
                        if abs(ky - y) <= 2.0:
                            key = ky
                            break
                    if key is None:
                        linesB[y] = [rb]
                    else:
                        linesB[key].append(rb)
                for ky, items in sorted(linesB.items(), key=lambda kv: kv[0]):
                    rate = None
                    fee = None
                    fee_bbox = None
                    rate_bbox = None
                    for it in items:
                        t = it["text"]
                        if percent_pat.match(t):
                            rate = t
                            rate_bbox = it.get("bbox")  # 记录税率坐标
                        elif money_pat.match(t):
                            if col34_x_B is None or it["x"] >= (col34_x_B - 20.0):
                                fee = t.replace(",", "")
                                fee_bbox = it.get("bbox")
                    if fee or rate:
                        taxes_list.append({
                            "y": float(ky),
                            "rate": rate or "",
                            "amount": amount_value or "",
                            "fee": fee or "",
                            "fee_bbox": fee_bbox or [],
                            "rate_bbox": rate_bbox or []  # 添加税率坐标
                        })
        except Exception as _:
            pass

        return {
            "line_no": line_no,
            "item_name": normalized_name,
            "line_no_bbox": line_no_block["bbox"],
            "item_name_bbox": best_match["bbox"],
            "page": line_no_page,
            "region_bounds": {
                "x_min": min(line_no_block["bbox"][0], best_match["bbox"][0]),
                "y_min": min(line_no_block["bbox"][1], best_match["bbox"][1]),
                "x_max": max(line_no_block["bbox"][2], best_match["bbox"][2]),
                "y_max": max(line_no_block["bbox"][3], best_match["bbox"][3])
            },
            "confidence": best_match["keyword_count"],
            "hs_code": hs_code,
            "hs_code_bbox": hs_bbox,
            "amount": amount_value,
            "amount_bbox": amount_bbox,
            "amounts": amounts_list,
            "taxes": taxes_list
        }
    
    def _normalize_item_name(self, text: str) -> str:
        """
        标准化商品名称
        
        Args:
            text: 原始商品名称文本
            
        Returns:
            标准化后的商品名称
        """
        # 清理和标准化文本
        normalized = re.sub(r'\s+', ' ', text.strip().upper())
        normalized = normalized.replace(',', ', ')
        normalized = re.sub(r'\s+,\s+', ', ', normalized)
        normalized = re.sub(r'\s+<\s*', ' <', normalized)
        normalized = re.sub(r'\s*%\s*', '%', normalized)
        
        return normalized
    
def test_parser():
    """测试解析器"""
    parser = TaxFormParser()
    
    # 测试现有的PDF文件
    pdf_file = "627a.pdf"
    result = parser.parse_pdf(pdf_file)
    
    print("\n=== 解析结果 ===")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    
    return result

def test_first_step():
    """专门测试第一步：定位商品区域和提取行号、品名"""
    print("=" * 60)
    print("🧪 测试第一步：商品区域定位和行号品名提取")
    print("=" * 60)
    
    parser = TaxFormParser()
    
    # 使用指定的PDF文件
    pdf_file = "160-94927711-原始税单.pdf"
    print(f"📄 测试文件: {pdf_file}")
    
    try:
        # 打开PDF文件
        doc = fitz.open(pdf_file)
        print(f"✅ PDF文件打开成功 - 页数: {len(doc)}")
        
        # 执行第一步：定位商品区域
        print("\n🔍 开始执行第一步...")
        item_regions = parser._locate_item_regions(doc)
        
        if not item_regions:
            print("❌ 未找到任何商品区域")
        else:
            print(f"✅ 成功找到 {len(item_regions)} 个商品区域")
            print("\n📋 商品区域详情:")
            print("-" * 60)
            
            for i, region in enumerate(item_regions, 1):
                print(f"\n🏷️ 商品 {i}:")
                print(f"   📌 行号: {region['line_no']}")
                print(f"   🏷️ 品名: {region['item_name']}")
                print(f"   📄 页面: 第{region['page']+1}页")
                print(f"   📍 行号位置: ({region['line_no_bbox'][0]:.1f}, {region['line_no_bbox'][1]:.1f})")
                print(f"   📍 品名位置: ({region['item_name_bbox'][0]:.1f}, {region['item_name_bbox'][1]:.1f})")
                print(f"   🎯 置信度: {region['confidence']} 个关键词匹配")
                print(f"   📐 区域范围: X({region['region_bounds']['x_min']:.1f}-{region['region_bounds']['x_max']:.1f}), Y({region['region_bounds']['y_min']:.1f}-{region['region_bounds']['y_max']:.1f})")
        
        doc.close()
        
        print("\n" + "=" * 60)
        print(f"🎉 第一步测试完成！共找到 {len(item_regions)} 个商品区域")
        print("=" * 60)
        
        return item_regions
        
    except Exception as e:
        print(f"❌ 测试失败: {str(e)}")
        import traceback
        traceback.print_exc()
        return None

def debug_missing_items():
    """调试分析缺失商品行号的原因"""
    print("\n" + "=" * 80)
    print("🔍 调试分析：为什么某些行号找不到对应商品名称")
    print("=" * 80)
    
    import fitz
    
    pdf_file = "160-94927711-原始税单.pdf"
    
    try:
        doc = fitz.open(pdf_file)
        print(f"📄 PDF文件: {pdf_file}")
        print(f"📃 总页数: {len(doc)}")
        
        # 收集所有文本信息
        all_text_blocks = []
        for page_num, page in enumerate(doc):
            text_dict = page.get_text("dict")
            for block in text_dict.get("blocks", []):
                if "lines" in block:
                    for line in block["lines"]:
                        for span in line["spans"]:
                            text = span.get("text", "").strip()
                            if text:
                                bbox = span["bbox"]
                                all_text_blocks.append({
                                    "text": text,
                                    "bbox": [bbox[0], bbox[1], bbox[2], bbox[3]],
                                    "page": page_num
                                })
        
        # 按页面和Y坐标排序
        all_text_blocks.sort(key=lambda x: (x["page"], x["bbox"][1]))
        
        # 查找缺失的行号
        missing_line_nos = ["001", "007", "013", "017", "020", "021", "022", "023"]
        line_no_pattern = r'^\d{3}$'
        
        print(f"\n📋 分析缺失的行号: {missing_line_nos}")
        print("-" * 80)
        
        for missing_no in missing_line_nos:
            print(f"\n🔍 分析行号: {missing_no}")
            
            # 找到这个行号的位置
            line_no_blocks = []
            for block in all_text_blocks:
                if block["text"] == missing_no and block["bbox"][0] < 200:
                    line_no_blocks.append(block)
            
            if not line_no_blocks:
                print(f"   ❌ 未在PDF中找到行号 {missing_no}")
                continue
                
            for line_no_block in line_no_blocks:
                print(f"   📍 找到行号位置: 第{line_no_block['page']+1}页, X={line_no_block['bbox'][0]:.1f}, Y={line_no_block['bbox'][1]:.1f}")
                
                # 分析该行号周围的文本
                line_no_y = line_no_block["bbox"][1]
                line_no_x = line_no_block["bbox"][0]
                line_no_page = line_no_block["page"]
                
                print(f"   📝 周围文本分析 (Y范围: {line_no_y-200:.1f} ~ {line_no_y+200:.1f}):")
                
                nearby_texts = []
                for block in all_text_blocks:
                    if block["page"] != line_no_page:
                        continue
                    
                    block_y = block["bbox"][1]
                    block_x = block["bbox"][0]
                    
                    # 在合理范围内的文本
                    if (abs(block_y - line_no_y) <= 200 and 
                        line_no_x <= block_x <= 600):
                        
                        distance = abs(block_y - line_no_y)
                        nearby_texts.append({
                            "text": block["text"],
                            "x": block_x,
                            "y": block_y,
                            "distance": distance
                        })
                
                # 按距离排序
                nearby_texts.sort(key=lambda x: x["distance"])
                
                # 显示最近的20个文本
                print(f"     最近的文本块 (前20个):")
                for i, text_info in enumerate(nearby_texts[:20]):
                    text = text_info["text"]
                    if len(text) > 50:
                        text = text[:50] + "..."
                    print(f"       {i+1:2d}. [{text_info['distance']:5.1f}] X={text_info['x']:5.1f} Y={text_info['y']:5.1f} '{text}'")
                
                # 检查是否有可能的商品名称（降低标准）
                potential_items = []
                extended_keywords = [
                    "DRESS", "SKIRT", "SKIRTS", "WOMEN", "WOM", "LADIES", "GIRLS", "GRL",
                    "SYNTH", "SYN", "FIB", "FIBER", "WOOL", "WOL", "COTTON", "COT",
                    "OTHER", "WOVE", "KNIT", "SUIT", "JACKET", "SWEATER", "BLOUSE",
                    "TEXTILE", "FABRIC", "GARMENT", "APPAREL", "CLOTHING"
                ]
                
                for text_info in nearby_texts:
                    text = text_info["text"]
                    if len(text) >= 8:  # 降低长度要求
                        text_upper = text.upper()
                        keyword_count = sum(1 for kw in extended_keywords if kw in text_upper)
                        if keyword_count >= 1:  # 降低关键词要求
                            potential_items.append({
                                "text": text,
                                "keyword_count": keyword_count,
                                "distance": text_info["distance"],
                                "x": text_info["x"],
                                "y": text_info["y"]
                            })
                
                if potential_items:
                    print(f"     🎯 可能的商品名称 (降低标准后):")
                    potential_items.sort(key=lambda x: (-x["keyword_count"], x["distance"]))
                    for item in potential_items[:5]:
                        print(f"       ⭐ [{item['keyword_count']}关键词] [{item['distance']:5.1f}距离] '{item['text']}'")
                else:
                    print(f"     ❌ 即使降低标准也未找到可能的商品名称")
        
        doc.close()
        
    except Exception as e:
        print(f"❌ 调试失败: {str(e)}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    test_first_step()
