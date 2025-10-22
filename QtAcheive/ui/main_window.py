from PyQt5.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, 
                             QPushButton, QFileDialog, QLabel, QMessageBox,
                             QTextEdit, QProgressBar, QGroupBox)
from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtGui import QFont
TaxFormParser = None
# 延迟导入避免打包后启动阶段加载沉重依赖
DetailWindow = None
import os


class ParseThread(QThread):
    """PDF解析线程"""
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    progress = pyqtSignal(str)
    
    def __init__(self, pdf_path):
        super().__init__()
        self.pdf_path = pdf_path
        
    def run(self):
        try:
            self.progress.emit("正在初始化解析器...")
            global TaxFormParser
            if TaxFormParser is None:
                from tax_form_parser import TaxFormParser as _TaxFormParser
                TaxFormParser = _TaxFormParser
            parser = TaxFormParser()

            # 追加启动日志，便于定位打包后崩溃点
            try:
                import os, sys
                base_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
                log_dir = os.path.join(base_dir, 'logs')
                os.makedirs(log_dir, exist_ok=True)
                with open(os.path.join(log_dir, 'startup.log'), 'a', encoding='utf-8') as f:
                    f.write("ParseThread: TaxFormParser created\n")
            except Exception:
                pass
            
            self.progress.emit("正在解析PDF文件...")
            result = parser.parse_pdf(self.pdf_path)
            
            self.finished.emit(result)
        except Exception as e:
            self.error.emit(str(e))


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.current_pdf_path = None
        self.detail_window = None
        # 启动日志：进入MainWindow
        try:
            import os, sys
            base_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
            log_dir = os.path.join(base_dir, 'logs')
            os.makedirs(log_dir, exist_ok=True)
            with open(os.path.join(log_dir, 'startup.log'), 'a', encoding='utf-8') as f:
                f.write("MainWindow.__init__ start\n")
        except Exception:
            pass

        self.init_ui()

        try:
            import os, sys
            base_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
            with open(os.path.join(base_dir, 'logs', 'startup.log'), 'a', encoding='utf-8') as f:
                f.write("MainWindow.__init__ end\n")
        except Exception:
            pass
        
    def init_ui(self):
        # 记录进入init_ui
        try:
            import os, sys
            base_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
            with open(os.path.join(base_dir, 'logs', 'startup.log'), 'a', encoding='utf-8') as f:
                f.write("init_ui start\n")
        except Exception:
            pass

        self.setWindowTitle('PDF税单解析器')
        
        # 设置窗口大小
        window_width = 900
        window_height = 600
        self.resize(window_width, window_height)
        
        # 窗口居中显示（使用更安全的方法）
        try:
            from PyQt5.QtWidgets import QApplication
            screen = QApplication.desktop().screenGeometry()
            x = (screen.width() - window_width) // 2
            y = (screen.height() - window_height) // 2
            self.move(x, y)
        except Exception:
            # 如果居中失败，使用默认位置
            pass
        
        # 设置窗口图标（如果有ico文件）
        # from PyQt5.QtGui import QIcon
        # self.setWindowIcon(QIcon('app.ico'))
        
        # 创建中央部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 主布局
        main_layout = QVBoxLayout(central_widget)
        main_layout.setSpacing(20)
        main_layout.setContentsMargins(30, 30, 30, 30)
        
        # 标题区域
        title_layout = QVBoxLayout()
        title_label = QLabel('PDF税单解析器')
        title_font = QFont()
        title_font.setPointSize(24)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet('color: #1976D2;')  # 蓝色主题
        title_layout.addWidget(title_label)
        
        subtitle_label = QLabel('自动提取税单中的商品信息和金额')
        subtitle_font = QFont()
        subtitle_font.setPointSize(12)
        subtitle_label.setFont(subtitle_font)
        subtitle_label.setAlignment(Qt.AlignCenter)
        subtitle_label.setStyleSheet('color: #666;')
        title_layout.addWidget(subtitle_label)
        
        main_layout.addLayout(title_layout)
        main_layout.addSpacing(20)
        
        # 文件选择区域
        file_group = QGroupBox("步骤1  选择PDF文件")
        file_group.setStyleSheet('''
            QGroupBox {
                font-size: 13pt;
                font-weight: bold;
                color: #2196F3;
                border: 2px solid #2196F3;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 15px;
                background-color: #f8f9fa;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 15px;
                padding: 0 8px;
                background-color: white;
            }
        ''')
        file_layout = QVBoxLayout()
        
        # 文件路径显示
        self.label_file = QLabel('未选择文件')
        self.label_file.setStyleSheet('''
            QLabel {
                background-color: #f5f5f5;
                padding: 15px;
                border-radius: 5px;
                font-size: 11pt;
            }
        ''')
        self.label_file.setWordWrap(True)
        file_layout.addWidget(self.label_file)
        
        # 打开文件按钮
        self.btn_open = QPushButton('选择PDF文件')
        self.btn_open.clicked.connect(self.open_pdf)
        self.btn_open.setStyleSheet('''
            QPushButton {
                background-color: #2196F3;
                color: white;
                font-size: 12pt;
                font-weight: bold;
                padding: 15px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #1976D2;
            }
            QPushButton:pressed {
                background-color: #0D47A1;
            }
        ''')
        file_layout.addWidget(self.btn_open)
        
        file_group.setLayout(file_layout)
        main_layout.addWidget(file_group)
        
        # 解析区域
        parse_group = QGroupBox("步骤2  解析PDF")
        parse_group.setStyleSheet('''
            QGroupBox {
                font-size: 13pt;
                font-weight: bold;
                color: #4CAF50;
                border: 2px solid #4CAF50;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 15px;
                background-color: #f8f9fa;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 15px;
                padding: 0 8px;
                background-color: white;
            }
        ''')
        parse_layout = QVBoxLayout()
        
        # 解析按钮
        self.btn_parse = QPushButton('开始解析')
        self.btn_parse.clicked.connect(self.parse_pdf)
        self.btn_parse.setEnabled(False)
        self.btn_parse.setStyleSheet('''
            QPushButton {
                background-color: #4CAF50;
                color: white;
                font-size: 12pt;
                font-weight: bold;
                padding: 15px;
                border-radius: 6px;
                border: none;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
            QPushButton:pressed {
                background-color: #3d8b40;
            }
            QPushButton:disabled {
                background-color: #cccccc;
                color: #666666;
            }
        ''')
        parse_layout.addWidget(self.btn_parse)
        
        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet('''
            QProgressBar {
                border: 2px solid #ddd;
                border-radius: 5px;
                text-align: center;
                height: 25px;
            }
            QProgressBar::chunk {
                background-color: #4CAF50;
                border-radius: 3px;
            }
        ''')
        self.progress_bar.setVisible(False)
        parse_layout.addWidget(self.progress_bar)
        
        # 状态信息
        self.label_status = QLabel('')
        self.label_status.setAlignment(Qt.AlignCenter)
        self.label_status.setStyleSheet('color: #666; font-size: 10pt;')
        parse_layout.addWidget(self.label_status)
        
        parse_group.setLayout(parse_layout)
        main_layout.addWidget(parse_group)
        
        # 日志区域
        log_group = QGroupBox("解析日志")
        log_group.setStyleSheet('''
            QGroupBox {
                font-size: 13pt;
                font-weight: bold;
                color: #666;
                border: 2px solid #ddd;
                border-radius: 8px;
                margin-top: 10px;
                padding-top: 15px;
                background-color: #f8f9fa;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 15px;
                padding: 0 8px;
                background-color: white;
            }
        ''')
        log_layout = QVBoxLayout()
        
        self.text_log = QTextEdit()
        self.text_log.setReadOnly(True)
        self.text_log.setStyleSheet('''
            QTextEdit {
                background-color: #f9f9f9;
                border: 1px solid #ddd;
                border-radius: 5px;
                font-family: Consolas, Monaco, monospace;
                font-size: 9pt;
                padding: 10px;
            }
        ''')
        log_layout.addWidget(self.text_log)
        
        log_group.setLayout(log_layout)
        main_layout.addWidget(log_group)
        
        self.statusBar().showMessage('就绪 - 请选择PDF文件')

        # 记录init_ui完成
        try:
            import os, sys
            base_dir = os.path.dirname(sys.executable) if getattr(sys, 'frozen', False) else os.path.dirname(os.path.abspath(__file__))
            with open(os.path.join(base_dir, 'logs', 'startup.log'), 'a', encoding='utf-8') as f:
                f.write("init_ui end\n")
        except Exception:
            pass
        
    def open_pdf(self):
        """打开PDF文件"""
        # 设置默认路径为桌面
        import os
        desktop_path = os.path.join(os.path.expanduser('~'), 'Desktop')
        
        file_path, _ = QFileDialog.getOpenFileName(
            self, '选择PDF文件', desktop_path, 'PDF文件 (*.pdf)'
        )
        
        if file_path:
            self.current_pdf_path = file_path
            file_name = os.path.basename(file_path)
            file_size = os.path.getsize(file_path)
            file_size_mb = file_size / (1024 * 1024)
            
            # 更新UI
            self.label_file.setText(f'文件名: {file_name}\n文件大小: {file_size_mb:.2f} MB\n文件路径: {file_path}')
            self.btn_parse.setEnabled(True)
            self.text_log.append(f'[√] 已选择文件: {file_name}')
            self.text_log.append(f'    文件大小: {file_size_mb:.2f} MB')
            self.statusBar().showMessage(f'已选择: {file_name}')
            
    def parse_pdf(self):
        """解析PDF文件"""
        if not self.current_pdf_path:
            QMessageBox.warning(self, '警告', '请先选择PDF文件')
            return
            
        # 禁用按钮
        self.btn_parse.setEnabled(False)
        self.btn_open.setEnabled(False)
        
        # 显示进度条
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)  # 不确定进度
        
        # 清空日志
        self.text_log.append('\n' + '='*50)
        self.text_log.append('>> 开始解析PDF文件...')
        self.text_log.append('='*50)
        
        # 创建解析线程
        self.parse_thread = ParseThread(self.current_pdf_path)
        self.parse_thread.finished.connect(self.on_parse_finished)
        self.parse_thread.error.connect(self.on_parse_error)
        self.parse_thread.progress.connect(self.on_parse_progress)
        self.parse_thread.start()
        
    def on_parse_progress(self, message):
        """解析进度更新"""
        self.text_log.append(f'[...] {message}')
        self.label_status.setText(message)
        
    def on_parse_finished(self, result):
        """解析完成"""
        # 隐藏进度条
        self.progress_bar.setVisible(False)
        
        # 恢复按钮
        self.btn_parse.setEnabled(True)
        self.btn_open.setEnabled(True)
        
        if result.get('success'):
            total_items = result.get('total_items', 0)
            duration = result.get('performance', {}).get('total_duration', 0)
            
            self.text_log.append('\n' + '='*50)
            self.text_log.append('[√] 解析成功！')
            self.text_log.append('='*50)
            self.text_log.append(f'解析结果:')
            self.text_log.append(f'  >> 商品数量: {total_items} 个')
            self.text_log.append(f'  >> 解析耗时: {duration:.2f} 秒')
            self.text_log.append(f'  >> 消息: {result.get("message", "")}')
            
            # 显示商品列表
            items = result.get('items', [])
            if items:
                self.text_log.append(f'\n商品列表预览 (前5项):')
                for i, item in enumerate(items[:5], 1):
                    line_no = item.get('line_no', '-')
                    desc = item.get('description', '')[:50]
                    amount = item.get('amount', '-')
                    self.text_log.append(f'  {i}. 行号:{line_no} | 金额:{amount} | {desc}...')
            
            self.label_status.setText(f'解析完成 - 共 {total_items} 个商品')
            self.statusBar().showMessage(f'解析成功 - 共 {total_items} 个商品')
            
            # 自动打开详情窗口
            self.open_detail_window(result)
            
        else:
            error_msg = result.get('message', '未知错误')
            self.text_log.append('\n' + '='*50)
            self.text_log.append('[X] 解析失败')
            self.text_log.append('='*50)
            self.text_log.append(f'错误信息: {error_msg}')
            
            self.label_status.setText('解析失败')
            self.statusBar().showMessage('解析失败')
            
            QMessageBox.critical(self, '解析失败', f'PDF解析失败:\n{error_msg}')
            
    def on_parse_error(self, error_msg):
        """解析错误"""
        # 隐藏进度条
        self.progress_bar.setVisible(False)
        
        # 恢复按钮
        self.btn_parse.setEnabled(True)
        self.btn_open.setEnabled(True)
        
        self.text_log.append('\n' + '='*50)
        self.text_log.append('[X] 解析过程中发生错误')
        self.text_log.append('='*50)
        self.text_log.append(f'错误信息: {error_msg}')
        
        self.label_status.setText('解析错误')
        self.statusBar().showMessage('解析错误')
        
        QMessageBox.critical(self, '错误', f'解析过程中发生错误:\n{error_msg}')
        
    def open_detail_window(self, parsed_data):
        """打开详情窗口"""
        try:
            global DetailWindow
            if DetailWindow is None:
                from ui.detail_window import DetailWindow as _DetailWindow
                DetailWindow = _DetailWindow
            # 关闭之前的详情窗口
            if self.detail_window:
                self.detail_window.close()
            
            # 创建新的详情窗口
            self.detail_window = DetailWindow(self.current_pdf_path, parsed_data, self)
            self.detail_window.save_completed.connect(self.on_save_completed)
            self.detail_window.show()
            
            self.text_log.append('\n[√] 已打开详情窗口，可以进行金额编辑')
            
        except Exception as e:
            QMessageBox.critical(self, '错误', f'无法打开详情窗口:\n{str(e)}')
            
    def on_save_completed(self, save_path):
        """保存完成回调"""
        self.text_log.append(f'\n[√] 已保存修改后的PDF: {save_path}')
        self.statusBar().showMessage(f'已保存: {save_path}')
