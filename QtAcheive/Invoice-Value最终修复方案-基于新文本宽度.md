# Invoice/Net Entered Value 最终修复方案 - 基于新文本宽度

## 问题核心（用户精准分析）

> "在首次替换时，需要**根据新文本的bbox来限制，而不是限制在原bbox的宽度内**。新文本的bbox的宽度更宽来适配新文本的宽度，**Y轴值还是和老文本保持一致**。"

### 关键理解
```
原文本: US $9763.00  (4位整数+2位小数) → 宽度约 65-70px
新文本: US $26525.00 (5位整数+2位小数) → 宽度约 80-85px

❌ 错误做法：在原bbox（70px）内写入新文本（需要85px）→ 截断
✅ 正确做法：根据新文本计算新bbox宽度（85px+余量）→ 完整
```

## 完整修复方案

### 步骤1：首次替换 - 构造新bbox

**位置**: `_update_invoice_net_value` (第1139-1181行)

#### 1.1 构造新文本
```python
new_full_text = sp_text.replace(original_amount, total_amount_str)
# "US $9763.00" -> "US $26525.00"
```

#### 1.2 获取字体信息
```python
fontsize = float(fmt.get('fontsize', 8.0))  # 8pt
is_bold = bool(fmt.get('flags', 0) & 16)    # False
fontname = fmt.get('fontname', 'Calibri')   # Calibri
```

#### 1.3 计算新文本宽度
```python
new_text_width = self._calculate_text_width(new_full_text, fontsize, None, fontname, flags)
# "US $26525.00" → 约 78-82px
```

#### 1.4 创建新bbox
```python
# ⭐ 关键：基于新文本宽度创建bbox
new_bbox = fitz.Rect(
    sp_bbox[0],                    # X左侧：保持原位置
    sp_bbox[1],                    # Y顶部：保持原位置
    sp_bbox[0] + new_text_width + 15,  # X右侧：新文本宽度 + 15px余量
    sp_bbox[3]                     # Y底部：保持原位置
)

# 示例：
# 原bbox: [280, 370, 350, 380] (宽度70px)
# 新bbox: [280, 370, 375, 380] (宽度95px = 80 + 15)
```

#### 1.5 清除范围覆盖新bbox
```python
clear_rect = fitz.Rect(
    sp_bbox[0] - 2.0,
    sp_bbox[1] - 2.0,
    new_bbox.x1 + 2.0,  # ⭐ 清除到新bbox的右边界
    sp_bbox[3] + 2.0
)
# [278, 368, 377, 382] - 覆盖到新文本右边界
```

#### 1.6 在新bbox中写入
```python
success = self._try_write_with_original_font(page, new_bbox, new_full_text, fmt)
# 使用新bbox，文本有足够空间，不会被截断 ✓
```

#### 1.7 返回新bbox
```python
return {
    'rect': [new_bbox.x0, new_bbox.y0, new_bbox.x1, new_bbox.y1],  # ⭐ 新bbox
    'new_full_text': new_full_text  # 保存完整文本
}
```

### 步骤2：二次调整 - 精确右对齐

**位置**: 二次调整主循环 (第1814-1835行)

#### 2.1 使用保存的完整文本
```python
if mod_type == 'total_value_invoice' and 'new_full_text' in mod:
    current_text = mod.get('new_full_text')  # "US $26525.00"
    logger.info(f"使用保存的完整文本: '{current_text}'")
```

#### 2.2 扩大清除范围
```python
if mod_type == 'total_value_invoice':
    expand_margin = 3.0
    clear_rect = Rect(
        rect.x0 - 3.0,
        rect.y0 - 3.0,
        rect.x1 + 3.0,  # ⭐ 清除可能超出的部分
        rect.y1 + 3.0
    )
```

#### 2.3 计算右对齐位置
```python
边框位置: 380px
边距: 3px
文本宽度: 78px
right_aligned_x = 380 - 3 - 78 = 299px
```

#### 2.4 给足够的写入宽度
```python
if mod_type == 'total_value_invoice':
    write_width = text_width * 1.3  # ⭐ 给30%余量
```

#### 2.5 写入到精确位置
```python
temp_rect = Rect(right_aligned_x, new_top_y, right_aligned_x + write_width, new_bottom_y)
write_text(page, temp_rect, clean_text)
```

### 步骤3：增强写入函数的宽度系数

**位置**: 
- `_try_write_with_original_font` (第2314-2353行)
- `_write_text_with_format` (第2548-2575行)
- 位置调整回退逻辑 (第2036-2063行)

```python
# ⭐ 动态宽度系数
width_multiplier = 3.5 if len(text) > 10 else 2.5

text_bbox_width = insert_point.x + len(text) * fontsize * width_multiplier

# 如果溢出，扩展到4.5倍
if has_overflow:
    text_bbox_width = insert_point.x + len(text) * fontsize * 4.5
```

## 完整流程示例

### 示例：修改为 26525.00

#### 首次替换
```
1. 原文本分析
   - 文本: "US $9763.00"
   - bbox: [280, 370, 350, 380]
   - 宽度: 70px

2. 新文本分析
   - 文本: "US $26525.00" (长度13)
   - 计算宽度: 78px

3. 创建新bbox
   - 新bbox: [280, 370, 373, 380]
   - 宽度: 93px (78 + 15余量)
   - X左侧: 280 (保持)
   - Y轴: 370-380 (保持)
   - X右侧: 373 (扩展)

4. 清除范围
   - [278, 368, 375, 382]
   - 覆盖到新bbox右边界 + 2px

5. 写入
   - 在新bbox [280, 370, 373, 380] 写入
   - 文本框宽度系数: 3.5 (长度13 > 10)
   - 实际文本框宽度: 13 × 8 × 3.5 = 364px
   - 结果: "US $26525.00" 完整显示 ✓
```

#### 二次调整
```
1. 读取文本
   - 使用保存的: "US $26525.00" (长度13)

2. 计算右对齐
   - 边框: 380px
   - 边距: 3px
   - 文本宽度: 78px
   - 右对齐X: 299px

3. 清除范围
   - rect: [280, 370, 373, 380]
   - 清除: [277, 367, 376, 383] (向外扩展3px)

4. 写入
   - 位置: [299, 370, ...]
   - 写入宽度: 78 × 1.3 = 101px
   - 文本框宽度系数: 3.5
   - 结果: "US $26525.00" 右对齐，距边框3px ✓
```

## 关键代码改动

### 改动1：计算新文本宽度 (第1143-1155行)
```python
# 计算新文本需要的实际宽度
new_text_width = self._calculate_text_width(new_full_text, fontsize, None, fontname, flags)

logger.info(f"原文本: '{sp_text}' 宽度约: {original_width:.2f}px")
logger.info(f"新文本: '{new_full_text}' 计算宽度: {new_text_width:.2f}px")
```

### 改动2：创建新bbox (第1157-1165行)
```python
# ⭐ X左侧和Y轴保持，X右侧根据新文本扩展
new_bbox = fitz.Rect(
    sp_bbox[0],                    # 保持
    sp_bbox[1],                    # 保持
    sp_bbox[0] + new_text_width + 15,  # ⭐ 扩展
    sp_bbox[3]                     # 保持
)
```

### 改动3：清除覆盖新bbox (第1167-1176行)
```python
clear_rect = fitz.Rect(
    sp_bbox[0] - 2.0,
    sp_bbox[1] - 2.0,
    new_bbox.x1 + 2.0,  # ⭐ 清除到新bbox右边界
    sp_bbox[3] + 2.0
)
```

### 改动4：返回新bbox (第1193-1202行)
```python
return {
    'rect': [new_bbox.x0, new_bbox.y0, new_bbox.x1, new_bbox.y1],  # ⭐ 新bbox
    'new_full_text': new_full_text
}
```

### 改动5：二次调整使用保存文本 (第1814-1824行)
```python
if mod_type == 'total_value_invoice' and 'new_full_text' in mod:
    current_text = mod.get('new_full_text')  # ⭐ 使用保存的
```

### 改动6：二次调整扩大清除 (第1970-1987行)
```python
if mod_type == 'total_value_invoice':
    expand_margin = 3.0
    clear_rect = Rect(rect.x0 - 3, rect.y0 - 3, rect.x1 + 3, rect.y1 + 3)
```

### 改动7：二次调整写入宽度 (第1992-1998行)
```python
if mod_type == 'total_value_invoice':
    write_width = text_width * 1.3
```

### 改动8：边距设置3px (第1707行)
```python
'total_value_invoice': 3
```

### 改动9：增强写入函数宽度系数 (三个函数)
```python
width_multiplier = 3.5 if len(text) > 10 else 2.5
# 溢出时扩展到 4.5倍
```

## 日志验证

### 首次替换日志
```
构造新完整文本: 'US $26525.00' (长度: 13)
原文本: 'US $9763.00' 宽度约: 70.00px
新文本: 'US $26525.00' 计算宽度: 78.00px
新bbox(基于新文本宽度): [280.00, 370.00, 373.00, 380.00]
  宽度变化: 70.00px -> 93.00px
清除范围(覆盖新bbox): [278.0, 368.0, 375.0, 382.0]
_try_write文本框: 长度=13, 系数=3.5, 宽度=364.00px
✓ 使用Calibri字体
```

### 二次调整日志
```
[total_value_invoice] 使用保存的完整文本: 'US $26525.00' (长度: 13)
[total_value_invoice] 二次调整清除(向外扩展3.0px): [277, 367, 376, 383]
[total_value_invoice] 二次调整写入宽度: 101.40px (文本宽度 78.00px × 1.3)
[total_value_invoice] unknown 右对齐计算:
  边框位置: 380.00px | 目标边距: 3px
  计算位置: 380.00 - 3 - 78.00 = 299.00
位置调整TextWriter文本框: 长度=13, 系数=3.5, 宽度=364.00px
✓ 位置调整完成
```

## 对比总结

| 阶段 | 原逻辑（错误） | 新逻辑（正确） |
|------|---------------|---------------|
| **首次替换bbox** | 使用原bbox (70px) ❌ | ✅ 计算新bbox (93px) |
| **首次清除范围** | 原bbox范围 | ✅ 覆盖新bbox范围 |
| **首次写入区域** | 受原bbox限制 | ✅ 使用新bbox |
| **返回坐标** | 原bbox | ✅ 新bbox |
| **二次文本来源** | 重新读取 | ✅ 使用保存的完整文本 |
| **二次清除范围** | 收缩1px | ✅ 扩展3px |
| **二次写入宽度** | text_width | ✅ text_width × 1.3 |
| **文本框系数** | 2× | ✅ 3.5× (长文本) |
| **边距** | 0px | ✅ 3px |
| **最终显示** | `US $26525.0` ❌ | ✅ `US $26525.00` |

## 核心原则

### ✅ 正确的两阶段策略

#### 阶段1：首次替换（完整性优先）
1. 根据**新文本**计算宽度
2. 创建**新bbox**（宽度适应新文本）
3. **Y轴保持**原值
4. **X左侧保持**原值
5. **X右侧扩展**到新文本宽度
6. 位置不需要精确（后续调整）

#### 阶段2：二次调整（对齐精确）
1. 使用**保存的完整文本**
2. **精确计算**右对齐位置
3. **扩大清除**范围（3px）
4. **给余量**（宽度×1.3）
5. 右对齐到边框3px

## 宽度计算详解

### 文本宽度估算
```python
def _calculate_text_width(text, fontsize, fontfile, fontname, flags):
    """
    Calibri字体估算（基础系数0.5）
    
    "US $9763.00"  (11字符) = 11 × 8 × 0.5 = 44px (估算)
                              实际约 65px (包含间距)
    
    "US $26525.00" (13字符) = 13 × 8 × 0.5 = 52px (估算)
                              实际约 78px (包含间距)
    """
```

### bbox宽度计算
```python
# 首次替换新bbox宽度
new_bbox_width = new_text_width + 15  # 计算宽度 + 15px余量
                = 78 + 15 = 93px

# 二次调整写入宽度
write_width = text_width * 1.3  # 给30%余量
            = 78 * 1.3 = 101px
```

### TextWriter文本框宽度
```python
# 动态系数
width_multiplier = 3.5 if len(text) > 10 else 2.5

# "US $26525.00" (长度13 > 10)
textbox_width = 13 × 8 × 3.5 = 364px  # PyMuPDF内部文本框

# 如果溢出
textbox_width = 13 × 8 × 4.5 = 468px
```

## 关键日志说明

### 宽度对比日志
```
原文本: 'US $9763.00' 宽度约: 70.00px
新文本: 'US $26525.00' 计算宽度: 78.00px
  宽度变化: 70.00px -> 93.00px
```
**验证点**: 新bbox宽度 > 原bbox宽度

### bbox对比日志
```
📍 原bbox: [280.00, 370.00, 350.00, 380.00] (原文本)
📍 新bbox: [280.00, 370.00, 373.00, 380.00] (新文本)
```
**验证点**: 
- X左侧相同 (280)
- Y轴相同 (370-380)
- X右侧扩展 (350→373)

### 文本框宽度日志
```
_try_write文本框: 长度=13, 系数=3.5, 宽度=364.00px
```
**验证点**: 
- 长度 = 13 ✓
- 系数 = 3.5 (因为13>10) ✓
- 宽度充足 ✓

## 测试验证清单

- [ ] 首次替换日志显示新bbox宽度 > 原bbox宽度
- [ ] 首次替换日志显示清除范围覆盖新bbox
- [ ] 首次替换完成，文本显示 `US $26525.00`（可能位置不精确）
- [ ] 二次调整日志显示使用保存的完整文本
- [ ] 二次调整日志显示文本框宽度系数 = 3.5
- [ ] 二次调整完成，文本显示 `US $26525.00`，右对齐距边框3px
- [ ] 无溢出警告
- [ ] 小数点后两位 `.00` 完整显示

## 代码修改位置汇总

| 函数 | 行号 | 修改内容 |
|------|------|---------|
| `_update_invoice_net_value` | 1143-1165 | 计算新文本宽度，创建新bbox |
| `_update_invoice_net_value` | 1167-1176 | 清除范围覆盖新bbox |
| `_update_invoice_net_value` | 1179-1181 | 在新bbox中写入 |
| `_update_invoice_net_value` | 1196 | 返回新bbox |
| 二次调整主循环 | 1814-1824 | 使用保存的完整文本 |
| 边距设置 | 1707 | 设置为3px |
| `_realign_text_to_margin` | 1970-1987 | 扩大清除范围 |
| `_realign_text_to_margin` | 1992-1998 | 写入宽度×1.3 |
| `_try_write_with_original_font` | 2314-2353 | 宽度系数3.5 |
| `_write_text_with_format` | 2548-2575 | 宽度系数3.5 |
| 位置调整回退 | 2036-2063 | 宽度系数3.5 |

## 为什么这样能解决问题

### 问题根源
原bbox是为**原文本**设计的（4位整数），新文本（5位整数）更长，必须创建更宽的bbox。

### 解决原理
1. **计算新宽度** → 知道需要多大空间
2. **创建新bbox** → X左侧和Y保持，X右侧扩展
3. **清除覆盖新范围** → 无残留
4. **写入到新bbox** → 文本不被截断
5. **保存完整文本** → 二次调整不丢失
6. **给足够余量** → 多级保险（15px + 1.3倍 + 3.5倍系数）

## 预期效果

### 视觉效果
```
首次替换后:
   US $26525.00        ← 完整显示，位置大概正确

二次调整后:
      US $26525.00 ││← 3px  ← 完整显示，精确右对齐
```

### 关键特性
- ✅ 小数点后两位 `.00` 完整
- ✅ Y轴位置保持不变
- ✅ 右对齐距边框3px
- ✅ 字体字号一致
- ✅ 支持任意长度金额

现在这个方案应该能彻底解决问题了！

