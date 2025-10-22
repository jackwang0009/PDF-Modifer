#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试解析结果 - 检查数据结构是否完整
"""

from tax_form_parser import TaxFormParser
import json
import sys


def test_parse_and_show_structure(pdf_file):
    """测试解析并显示完整的数据结构"""
    print("="*80)
    print("🔍 检查解析结果的完整性")
    print("="*80)
    print(f"📄 测试文件: {pdf_file}\n")
    
    parser = TaxFormParser()
    result = parser.parse_pdf(pdf_file)
    
    if result.get('success'):
        items = result.get('items', [])
        print(f"✅ 解析成功！共 {len(items)} 个商品\n")
        
        # 检查每个商品的数据结构
        for i, item in enumerate(items, 1):
            print(f"\n{'='*80}")
            print(f"📦 商品 {i}:")
            print(f"{'='*80}")
            print(f"  行号: {item.get('line_no')}")
            print(f"  描述: {item.get('description', '')[:60]}...")
            print(f"  HS编码: {item.get('hs_code')}")
            print(f"  金额: {item.get('amount')}")
            
            # 重点检查 position_info
            position_info = item.get('position_info', {})
            print(f"\n  📍 位置信息 (position_info):")
            print(f"    - page_num: {position_info.get('page_num')}")
            print(f"    - line_no_y: {position_info.get('line_no_y')}")
            
            # 检查 amounts
            amounts = position_info.get('amounts', [])
            print(f"\n  💰 金额坐标 (amounts): 共 {len(amounts)} 个")
            for j, amt_bbox in enumerate(amounts, 1):
                print(f"    {j}. {amt_bbox}")
            
            # 检查 taxes
            taxes = position_info.get('taxes', [])
            print(f"\n  📊 税费信息 (taxes): 共 {len(taxes)} 个")
            for j, tax in enumerate(taxes, 1):
                print(f"    {j}. 税率: {tax.get('rate')}")
                print(f"       税费: {tax.get('fee')}")
                print(f"       fee_bbox: {tax.get('fee_bbox')}")
                print(f"       rate_bbox: {tax.get('rate_bbox')}")
            
            # 判断是否缺少数据
            issues = []
            if not amounts:
                issues.append("❌ amounts 为空")
            if not taxes:
                issues.append("⚠️  taxes 为空（可能无税费，或未提取到）")
            
            if issues:
                print(f"\n  ⚠️  数据问题:")
                for issue in issues:
                    print(f"    {issue}")
            else:
                print(f"\n  ✅ 数据完整")
        
        # 保存完整结果到JSON文件
        output_file = pdf_file.replace('.pdf', '_parse_check.json')
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"\n\n💾 完整解析结果已保存到: {output_file}")
        print(f"   请查看此文件确认 amounts 和 taxes 数据是否完整\n")
        
    else:
        print("❌ 解析失败")
        print(f"错误: {result.get('message')}")
    
    print("="*80)
    return result


if __name__ == "__main__":
    if len(sys.argv) > 1:
        pdf_file = sys.argv[1]
    else:
        print("用法: python test_parse_result.py <pdf文件路径>")
        print("示例: python test_parse_result.py test.pdf\n")
        sys.exit(1)
    
    test_parse_and_show_structure(pdf_file)

