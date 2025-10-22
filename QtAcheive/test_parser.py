#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
测试税单解析器
"""

from tax_form_parser import TaxFormParser
import json
import sys


def test_parser(pdf_file):
    """测试解析器"""
    print("="*60)
    print("🧪 测试税单解析器")
    print("="*60)
    print(f"📄 测试文件: {pdf_file}\n")
    
    parser = TaxFormParser()
    result = parser.parse_pdf(pdf_file)
    
    if result.get('success'):
        print("✅ 解析成功！\n")
        print(f"📊 解析统计:")
        print(f"   - 商品数量: {result.get('total_items', 0)}")
        print(f"   - 解析耗时: {result.get('performance', {}).get('total_duration', 0):.3f}秒")
        print(f"   - 消息: {result.get('message', '')}\n")
        
        items = result.get('items', [])
        if items:
            print(f"📋 商品列表 (共 {len(items)} 个):")
            print("-"*60)
            for i, item in enumerate(items, 1):
                print(f"\n商品 {i}:")
                print(f"  行号: {item.get('line_no', '-')}")
                print(f"  描述: {item.get('description', '')[:60]}...")
                print(f"  HS编码: {item.get('hs_code', '-')}")
                print(f"  金额: {item.get('amount', '-')}")
                
                position = item.get('position_info', {})
                print(f"  页码: {position.get('page_num', '-')}")
        
        # 保存结果到JSON文件
        output_file = pdf_file.replace('.pdf', '_parsed.json')
        with open(output_file, 'w', encoding='utf-8') as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        print(f"\n💾 解析结果已保存到: {output_file}")
        
    else:
        print("❌ 解析失败")
        print(f"错误信息: {result.get('message', '未知错误')}")
        
    print("\n" + "="*60)
    return result


if __name__ == "__main__":
    if len(sys.argv) > 1:
        pdf_file = sys.argv[1]
    else:
        # 默认测试文件
        pdf_file = "test.pdf"
        print(f"⚠️  未指定PDF文件，使用默认文件: {pdf_file}")
        print(f"💡 使用方法: python test_parser.py <pdf文件路径>\n")
    
    try:
        test_parser(pdf_file)
    except FileNotFoundError:
        print(f"❌ 错误: 文件不存在 '{pdf_file}'")
        print(f"💡 请提供有效的PDF文件路径")
    except Exception as e:
        print(f"❌ 错误: {str(e)}")
        import traceback
        traceback.print_exc()

