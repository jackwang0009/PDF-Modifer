#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查商品008和009的金额提取情况"""

from tax_form_parser import TaxFormParser
import json

def check_amounts():
    parser = TaxFormParser()
    
    # 使用实际的PDF路径（根据之前的日志）
    pdf_path = r"C:/Users/11297/Desktop/160-94927711-原始税单.pdf"
    
    print("=" * 80)
    print("检查商品008和009的金额提取情况")
    print("=" * 80)
    
    result = parser.parse_pdf(pdf_path)
    
    if not result.get("success"):
        print(f"\n❌ 解析失败: {result.get('message')}")
        return
    
    items = result.get("items", [])
    
    # 查找商品008和009
    for item in items:
        line_no = item.get("line_no")
        if line_no in ["008", "009"]:
            print(f"\n{'='*80}")
            print(f"📦 商品{line_no}")
            print(f"{'='*80}")
            print(f"品名: {item.get('description', '')}")
            print(f"HS编码: {item.get('hs_code', '')}")
            print(f"主金额: {item.get('amount', '')}")
            
            # 检查position_info中的详细信息
            pos_info = item.get("position_info", {})
            amounts = pos_info.get("amounts", [])
            taxes = pos_info.get("taxes", [])
            
            print(f"\n💰 金额列表 (共{len(amounts)}个):")
            if amounts:
                for i, amt in enumerate(amounts, 1):
                    bbox = amt if isinstance(amt, list) else []
                    print(f"  {i}. 坐标: {bbox}")
            else:
                print("  ⚠️ 未找到金额！")
            
            print(f"\n💵 税费列表 (共{len(taxes)}个):")
            if taxes:
                for i, tax in enumerate(taxes, 1):
                    if isinstance(tax, dict):
                        print(f"  {i}. 税率: {tax.get('rate', '')}, 税费坐标: {tax.get('fee_bbox', [])}")
                    else:
                        print(f"  {i}. 数据: {tax}")
            else:
                print("  ⚠️ 未找到税费！")
    
    print(f"\n{'='*80}")
    print(f"总共解析 {len(items)} 个商品")
    print(f"{'='*80}")

if __name__ == '__main__':
    try:
        check_amounts()
    except FileNotFoundError as e:
        print(f"\n❌ 文件未找到")
        print(f"请确保PDF文件路径正确")
    except Exception as e:
        print(f"\n❌ 检查失败: {e}")
        import traceback
        traceback.print_exc()

