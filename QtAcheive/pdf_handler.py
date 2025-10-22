import fitz  # PyMuPDF
from PyQt5.QtGui import QPixmap, QImage
from PyQt5.QtCore import Qt


class PDFHandler:
    """简化的PDF处理类 - 仅用于预览"""
    
    def __init__(self):
        self.doc = None
        self.file_path = None
        
    def load_pdf(self, file_path):
        """加载PDF文件"""
        try:
            if self.doc:
                self.doc.close()
            self.doc = fitz.open(file_path)
            self.file_path = file_path
        except Exception as e:
            raise Exception(f"无法加载PDF文件: {str(e)}")
            
    def get_page_count(self):
        """获取页面数量"""
        if self.doc:
            return len(self.doc)
        return 0
        
    def get_page_text(self, page_num):
        """获取指定页面的文本"""
        if self.doc and 0 <= page_num < len(self.doc):
            page = self.doc[page_num]
            return page.get_text()
        return ""
        
    def render_page(self, page_num, zoom=1.0):
        """渲染PDF页面为图像"""
        if self.doc and 0 <= page_num < len(self.doc):
            page = self.doc[page_num]
            
            # 设置渲染矩阵（缩放）
            mat = fitz.Matrix(zoom, zoom)
            
            # 渲染页面
            pix = page.get_pixmap(matrix=mat)
            
            # 转换为QImage
            img_data = pix.samples
            qimg = QImage(img_data, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
            
            # 转换为QPixmap
            return QPixmap.fromImage(qimg)
            
        return None
        
    def save_pdf(self, output_path):
        """保存PDF文件"""
        if self.doc:
            self.doc.save(output_path)
            
    def close(self):
        """关闭PDF文档"""
        if self.doc:
            self.doc.close()
            self.doc = None
            
    def __del__(self):
        """析构函数"""
        self.close()
