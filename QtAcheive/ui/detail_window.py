from PyQt5.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QPushButton, QTableWidget, QTableWidgetItem, QLabel,
                             QMessageBox, QLineEdit, QHeaderView, QGroupBox,
                             QSplitter, QTextEdit, QScrollArea, QShortcut, QProgressBar, QDialog)
from PyQt5.QtCore import Qt, pyqtSignal, QThread
from PyQt5.QtGui import QPixmap, QKeySequence, QFont
import fitz
from pdf_modifier import TaxFormModifier


class ProgressDialog(QDialog):
    """进度显示对话框"""
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self.init_ui()
        
    def init_ui(self):
        """初始化UI"""
        self.setWindowTitle('保存进度')
        self.setModal(True)  # 模态对话框
        self.setFixedSize(500, 200)
        
        # 窗口居中
        if self.parent():
            parent_geo = self.parent().geometry()
            x = parent_geo.x() + (parent_geo.width() - 500) // 2
            y = parent_geo.y() + (parent_geo.height() - 200) // 2
            self.move(x, y)
        
        layout = QVBoxLayout(self)
        layout.setSpacing(20)
        layout.setContentsMargins(30, 30, 30, 30)
        
        # 标题
        title_label = QLabel('正在保存修改后的PDF文件...')
        title_font = QFont()
        title_font.setPointSize(12)
        title_font.setBold(True)
        title_label.setFont(title_font)
        title_label.setAlignment(Qt.AlignCenter)
        title_label.setStyleSheet('color: #2196F3;')
        layout.addWidget(title_label)
        
        # 进度条
        self.progress_bar = QProgressBar()
        self.progress_bar.setMinimum(0)
        self.progress_bar.setMaximum(100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setStyleSheet('''
            QProgressBar {
                border: 2px solid #4CAF50;
                border-radius: 8px;
                text-align: center;
                height: 35px;
                font-weight: bold;
                font-size: 11pt;
                background-color: #f5f5f5;
            }
            QProgressBar::chunk {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
                    stop:0 #4CAF50, stop:1 #8BC34A);
                border-radius: 6px;
            }
        ''')
        layout.addWidget(self.progress_bar)
        
        # 状态标签
        self.status_label = QLabel('正在准备...')
        self.status_label.setAlignment(Qt.AlignCenter)
        self.status_label.setStyleSheet('color: #666; font-size: 10pt;')
        layout.addWidget(self.status_label)
        
        layout.addStretch()
        
        # 禁止关闭按钮
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowCloseButtonHint)
    
    def update_progress(self, percent, message):
        """更新进度"""
        self.progress_bar.setValue(percent)
        self.status_label.setText(message)
    
    def set_completed(self):
        """设置为完成状态"""
        self.progress_bar.setValue(100)
        self.status_label.setText('✓ 保存完成！')
        self.status_label.setStyleSheet('color: #4CAF50; font-weight: bold; font-size: 10pt;')


class ModifyThread(QThread):
    """PDF修改线程"""
    finished = pyqtSignal(dict)
    error = pyqtSignal(str)
    progress = pyqtSignal(int, str)  # (进度百分比, 状态信息)
    
    def __init__(self, pdf_path, modifications, save_path):
        super().__init__()
        self.pdf_path = pdf_path
        self.modifications = modifications
        self.save_path = save_path
        
    def run(self):
        try:
            self.progress.emit(10, "正在初始化修改器...")
            modifier = TaxFormModifier()
            
            self.progress.emit(30, "正在打开PDF文件...")
            
            self.progress.emit(50, "正在应用修改...")
            result = modifier.modify_pdf(self.pdf_path, self.modifications, self.save_path)
            
            self.progress.emit(90, "正在保存文件...")
            
            if result.get('success'):
                self.progress.emit(100, "完成!")
                self.finished.emit(result)
            else:
                self.error.emit(result.get('message', '未知错误'))
                
        except Exception as e:
            self.error.emit(str(e))


class DetailWindow(QMainWindow):
    """详情页窗口 - 显示解析结果并允许编辑"""
    
    # 定义信号
    save_completed = pyqtSignal(str)  # 保存完成信号
    
    def __init__(self, pdf_path, parsed_data, parent=None):
        super().__init__(parent)
        self.pdf_path = pdf_path
        self.parsed_data = parsed_data
        self.items = parsed_data.get('items', [])
        self.modified_items = []  # 记录修改的项目
        self.current_page = 0
        self.doc = None
        self.zoom_level = 1.0  # 缩放比例，默认100%
        
        # 保存原始金额（用于恢复）
        self.original_amounts = {}
        for i, item in enumerate(self.items):
            self.original_amounts[i] = item.get('amount', '')
        
        self.init_ui()
        self.load_items()
        self.open_pdf()
        
    def init_ui(self):
        """初始化UI"""
        self.setWindowTitle('PDF解析详情 - 金额编辑')
        
        # 设置窗口大小
        window_width = 1600
        window_height = 900
        self.resize(window_width, window_height)
        
        # 窗口居中显示
        from PyQt5.QtWidgets import QDesktopWidget
        screen = QDesktopWidget().screenGeometry()
        x = (screen.width() - window_width) // 2
        y = (screen.height() - window_height) // 2
        self.move(x, y)
        
        # 创建中央部件
        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        
        # 主布局
        main_layout = QVBoxLayout(central_widget)
        
        # 顶部信息栏
        info_layout = QHBoxLayout()
        
        # 文件信息
        file_name = self.pdf_path.split('/')[-1].split('\\')[-1]
        self.label_file = QLabel(f'📄 文件: {file_name}')
        info_layout.addWidget(self.label_file)
        
        # 解析统计
        total_items = self.parsed_data.get('total_items', 0)
        self.label_stats = QLabel(f'📊 共解析 {total_items} 个商品')
        info_layout.addWidget(self.label_stats)
        
        info_layout.addStretch()
        
        # 保存按钮
        self.btn_save = QPushButton('💾 保存修改')
        self.btn_save.clicked.connect(self.save_modifications)
        self.btn_save.setEnabled(False)
        self.btn_save.setStyleSheet('QPushButton { background-color: #4CAF50; color: white; font-weight: bold; padding: 8px 16px; }')
        info_layout.addWidget(self.btn_save)
        
        main_layout.addLayout(info_layout)
        
        # 创建分割器
        splitter = QSplitter(Qt.Horizontal)
        
        # 左侧：商品列表和编辑区
        left_panel = self.create_item_list_panel()
        splitter.addWidget(left_panel)
        
        # 右侧：PDF预览
        right_panel = self.create_preview_panel()
        splitter.addWidget(right_panel)
        
        # 设置分割比例
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        
        main_layout.addWidget(splitter)
        
        # 添加键盘快捷键
        self.setup_shortcuts()
        
        self.statusBar().showMessage('就绪')
    
    def setup_shortcuts(self):
        """设置键盘快捷键"""
        # 缩放快捷键
        shortcut_zoom_in = QShortcut(QKeySequence('Ctrl++'), self)
        shortcut_zoom_in.activated.connect(self.zoom_in)
        
        shortcut_zoom_in2 = QShortcut(QKeySequence('Ctrl+='), self)  # 某些键盘上+需要按Shift
        shortcut_zoom_in2.activated.connect(self.zoom_in)
        
        shortcut_zoom_out = QShortcut(QKeySequence('Ctrl+-'), self)
        shortcut_zoom_out.activated.connect(self.zoom_out)
        
        shortcut_zoom_actual = QShortcut(QKeySequence('Ctrl+0'), self)
        shortcut_zoom_actual.activated.connect(self.zoom_actual)
        
        shortcut_zoom_fit = QShortcut(QKeySequence('Ctrl+9'), self)
        shortcut_zoom_fit.activated.connect(self.zoom_fit)
        
    def create_item_list_panel(self):
        """创建商品列表面板"""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        
        # 标题
        title = QLabel('📋 商品列表')
        title.setStyleSheet('font-size: 14pt; font-weight: bold;')
        layout.addWidget(title)
        
        # 创建表格
        self.table = QTableWidget()
        self.table.setColumnCount(5)
        self.table.setHorizontalHeaderLabels(['行号', '商品描述', 'HS编码', '金额', '操作'])
        
        # 设置表格属性
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(4, QHeaderView.ResizeToContents)
        
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        
        # 连接行选择信号
        self.table.cellClicked.connect(self.on_item_selected)
        
        layout.addWidget(self.table)
        
        # 编辑区
        edit_group = QGroupBox('编辑选中项')
        edit_group.setStyleSheet('''
            QGroupBox {
                font-weight: bold;
                border: 2px solid #ddd;
                border-radius: 5px;
                margin-top: 10px;
                padding-top: 15px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
            }
        ''')
        edit_layout = QVBoxLayout()
        
        # 行号和金额显示在同一行
        info_row = QHBoxLayout()
        info_row.addWidget(QLabel('行号:'))
        self.label_line_no = QLabel('-')
        self.label_line_no.setStyleSheet('font-weight: bold; color: #2196F3;')
        info_row.addWidget(self.label_line_no)
        info_row.addSpacing(20)
        info_row.addStretch()
        edit_layout.addLayout(info_row)
        
        # 金额编辑
        amount_layout = QHBoxLayout()
        amount_layout.addWidget(QLabel('金额:'))
        self.input_amount = QLineEdit()
        self.input_amount.setPlaceholderText('输入新的金额')
        self.input_amount.textChanged.connect(self.on_amount_changed)
        amount_layout.addWidget(self.input_amount)
        edit_layout.addLayout(amount_layout)
        
        # 更新按钮
        btn_layout = QHBoxLayout()
        self.btn_update = QPushButton('更新此项')
        self.btn_update.clicked.connect(self.update_current_item)
        self.btn_update.setEnabled(False)
        self.btn_update.setStyleSheet('''
            QPushButton {
                padding: 8px;
                font-size: 10pt;
            }
        ''')
        btn_layout.addWidget(self.btn_update)
        
        self.btn_reset = QPushButton('重置')
        self.btn_reset.clicked.connect(self.reset_current_item)
        self.btn_reset.setEnabled(False)
        self.btn_reset.setStyleSheet('''
            QPushButton {
                padding: 8px;
                font-size: 10pt;
            }
        ''')
        btn_layout.addWidget(self.btn_reset)
        
        edit_layout.addLayout(btn_layout)
        
        edit_group.setLayout(edit_layout)
        layout.addWidget(edit_group)
        
        # 批量修改区域
        batch_group = QGroupBox('批量修改金额')
        batch_group.setStyleSheet('''
            QGroupBox {
                font-weight: bold;
                border: 2px solid #FF9800;
                border-radius: 5px;
                margin-top: 10px;
                padding-top: 15px;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 10px;
                padding: 0 5px;
                color: #FF9800;
            }
        ''')
        batch_layout = QVBoxLayout()
        
        # 说明文字
        help_label = QLabel('按百分比调整所有商品金额（修改后四舍五入取整）')
        help_label.setStyleSheet('color: #666; font-size: 9pt;')
        batch_layout.addWidget(help_label)
        
        # 百分比输入
        ratio_layout = QHBoxLayout()
        ratio_layout.addWidget(QLabel('百分比:'))
        self.input_ratio = QLineEdit()
        self.input_ratio.setPlaceholderText('例如: 10')
        self.input_ratio.setMaximumWidth(100)
        ratio_layout.addWidget(self.input_ratio)
        ratio_layout.addWidget(QLabel('%'))
        ratio_layout.addStretch()
        batch_layout.addLayout(ratio_layout)
        
        # 批量修改按钮（增加和减少）
        batch_btn_layout = QHBoxLayout()
        self.btn_batch_increase = QPushButton('➕ 增加')
        self.btn_batch_increase.clicked.connect(self.batch_increase_amounts)
        self.btn_batch_increase.setStyleSheet('''
            QPushButton {
                background-color: #4CAF50;
                color: white;
                font-weight: bold;
                padding: 10px;
                font-size: 10pt;
            }
            QPushButton:hover {
                background-color: #45a049;
            }
        ''')
        batch_btn_layout.addWidget(self.btn_batch_increase)
        
        self.btn_batch_decrease = QPushButton('➖ 减少')
        self.btn_batch_decrease.clicked.connect(self.batch_decrease_amounts)
        self.btn_batch_decrease.setStyleSheet('''
            QPushButton {
                background-color: #FF5722;
                color: white;
                font-weight: bold;
                padding: 10px;
                font-size: 10pt;
            }
            QPushButton:hover {
                background-color: #E64A19;
            }
        ''')
        batch_btn_layout.addWidget(self.btn_batch_decrease)
        
        self.btn_batch_reset = QPushButton('🔄 恢复原值')
        self.btn_batch_reset.clicked.connect(self.batch_reset_amounts)
        self.btn_batch_reset.setEnabled(False)
        self.btn_batch_reset.setStyleSheet('''
            QPushButton {
                padding: 10px;
                font-size: 10pt;
            }
        ''')
        batch_btn_layout.addWidget(self.btn_batch_reset)
        
        batch_layout.addLayout(batch_btn_layout)
        
        batch_group.setLayout(batch_layout)
        layout.addWidget(batch_group)
        
        return panel
        
    def create_preview_panel(self):
        """创建PDF预览面板"""
        panel = QWidget()
        layout = QVBoxLayout(panel)
        
        # 标题
        title = QLabel('PDF预览')
        title.setStyleSheet('font-size: 14pt; font-weight: bold;')
        layout.addWidget(title)
        
        # 页面导航和缩放控制
        nav_layout = QHBoxLayout()
        
        # 页面导航
        self.btn_prev = QPushButton('上一页')
        self.btn_prev.clicked.connect(self.prev_page)
        nav_layout.addWidget(self.btn_prev)
        
        self.label_page = QLabel('0 / 0')
        self.label_page.setAlignment(Qt.AlignCenter)
        nav_layout.addWidget(self.label_page)
        
        self.btn_next = QPushButton('下一页')
        self.btn_next.clicked.connect(self.next_page)
        nav_layout.addWidget(self.btn_next)
        
        # 分隔线
        nav_layout.addSpacing(20)
        separator = QLabel('|')
        separator.setStyleSheet('color: #ccc;')
        nav_layout.addWidget(separator)
        nav_layout.addSpacing(20)
        
        # 缩放控制
        self.btn_zoom_out = QPushButton('缩小')
        self.btn_zoom_out.clicked.connect(self.zoom_out)
        self.btn_zoom_out.setToolTip('缩小 (Ctrl+-)')
        nav_layout.addWidget(self.btn_zoom_out)
        
        self.label_zoom = QLabel('100%')
        self.label_zoom.setAlignment(Qt.AlignCenter)
        self.label_zoom.setMinimumWidth(60)
        self.label_zoom.setStyleSheet('font-weight: bold;')
        nav_layout.addWidget(self.label_zoom)
        
        self.btn_zoom_in = QPushButton('放大')
        self.btn_zoom_in.clicked.connect(self.zoom_in)
        self.btn_zoom_in.setToolTip('放大 (Ctrl++)')
        nav_layout.addWidget(self.btn_zoom_in)
        
        self.btn_zoom_fit = QPushButton('适应')
        self.btn_zoom_fit.clicked.connect(self.zoom_fit)
        self.btn_zoom_fit.setToolTip('适应窗口大小')
        nav_layout.addWidget(self.btn_zoom_fit)
        
        self.btn_zoom_actual = QPushButton('实际')
        self.btn_zoom_actual.clicked.connect(self.zoom_actual)
        self.btn_zoom_actual.setToolTip('实际大小 (100%)')
        nav_layout.addWidget(self.btn_zoom_actual)
        
        layout.addLayout(nav_layout)
        
        # PDF预览区
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(False)  # 改为False以支持缩放
        self.scroll_area.setAlignment(Qt.AlignCenter)
        
        self.label_preview = QLabel()
        self.label_preview.setAlignment(Qt.AlignCenter)
        self.label_preview.setStyleSheet('QLabel { background-color: #f0f0f0; }')
        
        self.scroll_area.setWidget(self.label_preview)
        layout.addWidget(self.scroll_area)
        
        return panel
        
    def load_items(self):
        """加载商品列表到表格"""
        self.table.setRowCount(len(self.items))
        
        for row, item in enumerate(self.items):
            # 行号
            line_no_item = QTableWidgetItem(item.get('line_no', ''))
            line_no_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 0, line_no_item)
            
            # 商品描述
            desc = item.get('description', '')
            if len(desc) > 80:
                desc = desc[:80] + '...'
            self.table.setItem(row, 1, QTableWidgetItem(desc))
            
            # HS编码
            hs_item = QTableWidgetItem(item.get('hs_code', ''))
            hs_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 2, hs_item)
            
            # 金额
            amount = item.get('amount', '')
            amount_item = QTableWidgetItem(amount)
            amount_item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.table.setItem(row, 3, amount_item)
            
            # 操作列
            status_item = QTableWidgetItem('未修改')
            status_item.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(row, 4, status_item)
            
    def on_item_selected(self, row, col):
        """选中商品项"""
        if row < 0 or row >= len(self.items):
            return
            
        item = self.items[row]
        self.current_selected_row = row
        
        # 显示商品信息
        self.label_line_no.setText(item.get('line_no', '-'))
        self.input_amount.setText(item.get('amount', ''))
        
        # 启用编辑
        self.btn_update.setEnabled(False)
        self.btn_reset.setEnabled(True)
        
        # 跳转到对应页面
        position_info = item.get('position_info', {})
        page_num = position_info.get('page_num', 1) - 1
        if page_num != self.current_page:
            self.current_page = page_num
            self.update_preview()
            
    def on_amount_changed(self):
        """金额输入变化"""
        self.btn_update.setEnabled(True)
        
    def update_current_item(self):
        """更新当前选中项的金额"""
        if not hasattr(self, 'current_selected_row'):
            return
            
        row = self.current_selected_row
        new_amount = self.input_amount.text().strip()
        
        if not new_amount:
            QMessageBox.warning(self, '警告', '请输入金额')
            return
            
        # 更新items中的金额
        self.items[row]['amount'] = new_amount
        self.items[row]['modified'] = True
        
        # 记录修改
        if row not in [m['row'] for m in self.modified_items]:
            self.modified_items.append({
                'row': row,
                'item': self.items[row]
            })
        
        # 更新表格显示
        self.table.item(row, 3).setText(new_amount)
        self.table.item(row, 4).setText('✓ 已修改')
        self.table.item(row, 4).setForeground(Qt.blue)
        
        self.btn_save.setEnabled(True)
        self.statusBar().showMessage(f'已更新第 {row + 1} 项的金额')
        
        QMessageBox.information(self, '成功', '金额已更新，请点击"保存修改"按钮保存到PDF')
        
    def reset_current_item(self):
        """重置当前项"""
        self.input_amount.clear()
        self.label_line_no.setText('-')
        self.btn_update.setEnabled(False)
        self.btn_reset.setEnabled(False)
        
    def save_modifications(self):
        """保存所有修改到PDF"""
        if not self.modified_items:
            QMessageBox.warning(self, '提示', '没有需要保存的修改')
            return
            
        reply = QMessageBox.question(
            self, '确认保存',
            f'确定要保存 {len(self.modified_items)} 项修改吗？',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply != QMessageBox.Yes:
            return
            
        try:
            # 准备修改数据，转换为pdf_modifier期望的格式
            modifications = {
                'items': []
            }
            
            for mod in self.modified_items:
                item = mod['item']
                line_no = item.get('line_no', '')
                new_amount = item.get('amount', '')
                position_info = item.get('position_info', {})
                
                # 构建修改项
                mod_item = {
                    'line_no': line_no,
                    'new_amount': new_amount,
                    'position_info': position_info
                }
                
                modifications['items'].append(mod_item)
            
            # 选择保存路径（默认为桌面）
            from PyQt5.QtWidgets import QFileDialog
            import os
            desktop_path = os.path.join(os.path.expanduser('~'), 'Desktop')
            default_filename = os.path.basename(self.pdf_path).replace('.pdf', '_已修改.pdf')
            default_save_path = os.path.join(desktop_path, default_filename)
            
            save_path, _ = QFileDialog.getSaveFileName(
                self, '保存修改后的PDF', default_save_path, 'PDF文件 (*.pdf)'
            )
            
            if not save_path:
                return
            
            # 创建进度对话框
            self.progress_dialog = ProgressDialog(self)
            
            # 禁用保存按钮
            self.btn_save.setEnabled(False)
            
            # 创建并启动修改线程
            self.modify_thread = ModifyThread(self.pdf_path, modifications, save_path)
            self.modify_thread.finished.connect(self.on_modify_finished)
            self.modify_thread.error.connect(self.on_modify_error)
            self.modify_thread.progress.connect(self.on_modify_progress)
            self.modify_thread.start()
            
            # 显示进度对话框（模态）
            self.progress_dialog.show()
                
        except Exception as e:
            self.btn_save.setEnabled(True)
            QMessageBox.critical(self, '错误', f'保存失败: {str(e)}')
    
    def on_modify_progress(self, percent, message):
        """修改进度更新"""
        if hasattr(self, 'progress_dialog'):
            self.progress_dialog.update_progress(percent, message)
        self.statusBar().showMessage(message)
    
    def on_modify_finished(self, result):
        """修改完成"""
        save_path = self.modify_thread.save_path
        
        # 设置完成状态
        if hasattr(self, 'progress_dialog'):
            self.progress_dialog.set_completed()
            # 延迟关闭对话框，让用户看到完成状态
            from PyQt5.QtCore import QTimer
            QTimer.singleShot(500, self.progress_dialog.close)
        
        self.statusBar().showMessage(f'已保存到: {save_path}')
        
        QMessageBox.information(
            self, '保存成功', 
            f'PDF文件已成功保存！\n\n'
            f'保存路径: {save_path}\n'
            f'修改内容: {result.get("message", "")}'
        )
        
        self.save_completed.emit(save_path)
    
    def on_modify_error(self, error_msg):
        """修改错误"""
        # 关闭进度对话框
        if hasattr(self, 'progress_dialog'):
            self.progress_dialog.close()
        
        # 恢复保存按钮
        self.btn_save.setEnabled(True)
        
        self.statusBar().showMessage('保存失败')
        
        QMessageBox.critical(
            self, '保存失败', 
            f'PDF修改失败:\n{error_msg}'
        )
            
    def open_pdf(self):
        """打开PDF文件用于预览"""
        try:
            self.doc = fitz.open(self.pdf_path)
            self.update_preview()
        except Exception as e:
            QMessageBox.warning(self, '警告', f'无法加载PDF预览: {str(e)}')
            
    def update_preview(self):
        """更新PDF预览"""
        if not self.doc:
            return
            
        try:
            page = self.doc[self.current_page]
            
            # 使用当前缩放比例渲染页面
            mat = fitz.Matrix(self.zoom_level, self.zoom_level)
            pix = page.get_pixmap(matrix=mat)
            
            # 转换为QPixmap
            from PyQt5.QtGui import QImage
            img_data = pix.samples
            qimg = QImage(img_data, pix.width, pix.height, pix.stride, QImage.Format_RGB888)
            pixmap = QPixmap.fromImage(qimg)
            
            self.label_preview.setPixmap(pixmap)
            self.label_preview.adjustSize()  # 调整label大小以适应新的pixmap
            
            # 更新页面信息
            total_pages = len(self.doc)
            self.label_page.setText(f'{self.current_page + 1} / {total_pages}')
            
            # 更新缩放信息
            self.label_zoom.setText(f'{int(self.zoom_level * 100)}%')
            
            # 更新按钮状态
            self.btn_prev.setEnabled(self.current_page > 0)
            self.btn_next.setEnabled(self.current_page < total_pages - 1)
            
            # 更新缩放按钮状态
            self.btn_zoom_out.setEnabled(self.zoom_level > 0.25)
            self.btn_zoom_in.setEnabled(self.zoom_level < 4.0)
            
        except Exception as e:
            print(f'预览更新失败: {str(e)}')
            
    def prev_page(self):
        """上一页"""
        if self.current_page > 0:
            self.current_page -= 1
            self.update_preview()
            
    def next_page(self):
        """下一页"""
        if self.doc and self.current_page < len(self.doc) - 1:
            self.current_page += 1
            self.update_preview()
    
    def zoom_in(self):
        """放大"""
        if self.zoom_level < 4.0:
            self.zoom_level = min(4.0, self.zoom_level + 0.25)
            self.update_preview()
    
    def zoom_out(self):
        """缩小"""
        if self.zoom_level > 0.25:
            self.zoom_level = max(0.25, self.zoom_level - 0.25)
            self.update_preview()
    
    def zoom_actual(self):
        """实际大小 (100%)"""
        self.zoom_level = 1.0
        self.update_preview()
    
    def zoom_fit(self):
        """适应窗口大小"""
        if not self.doc:
            return
        
        try:
            # 获取当前页面尺寸
            page = self.doc[self.current_page]
            page_rect = page.rect
            page_width = page_rect.width
            page_height = page_rect.height
            
            # 获取可用显示区域大小
            scroll_width = self.scroll_area.viewport().width() - 20  # 减去边距
            scroll_height = self.scroll_area.viewport().height() - 20
            
            # 计算适应宽度和高度的缩放比例
            zoom_w = scroll_width / page_width
            zoom_h = scroll_height / page_height
            
            # 选择较小的缩放比例，确保整页可见
            self.zoom_level = min(zoom_w, zoom_h, 4.0)
            self.zoom_level = max(self.zoom_level, 0.25)  # 限制最小缩放
            
            self.update_preview()
        except Exception as e:
            print(f'适应窗口失败: {str(e)}')
            
    def batch_increase_amounts(self):
        """批量增加所有商品金额"""
        self._batch_modify_amounts_by_percent(increase=True)
    
    def batch_decrease_amounts(self):
        """批量减少所有商品金额"""
        self._batch_modify_amounts_by_percent(increase=False)
    
    def _batch_modify_amounts_by_percent(self, increase=True):
        """批量修改所有商品金额（内部方法）"""
        percent_text = self.input_ratio.text().strip()
        
        if not percent_text:
            QMessageBox.warning(self, '警告', '请输入百分比')
            return
        
        try:
            percent = float(percent_text)
        except ValueError:
            QMessageBox.warning(self, '警告', '百分比格式错误，请输入数字（如 10）')
            return
        
        if percent <= 0:
            QMessageBox.warning(self, '警告', '百分比必须大于0')
            return
        
        # 计算实际比例
        if increase:
            ratio = 1 + (percent / 100.0)  # 增加：1.1 表示增加10%
            action_text = "增加"
        else:
            ratio = 1 - (percent / 100.0)  # 减少：0.9 表示减少10%
            action_text = "减少"
            
            if ratio <= 0:
                QMessageBox.warning(self, '警告', f'减少百分比不能大于或等于100%')
                return
        
        # 确认操作
        reply = QMessageBox.question(
            self, '确认批量修改',
            f'确定要将所有商品金额{action_text} {percent}% 吗？\n'
            f'（修改后的金额将四舍五入取整）\n'
            f'例如：原金额 100 → 新金额 {round(100 * ratio)}',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply != QMessageBox.Yes:
            return
        
        # 执行批量修改
        modified_count = 0
        for row in range(len(self.items)):
            item = self.items[row]
            original_amount = item.get('amount', '')
            
            if not original_amount:
                continue
            
            try:
                # 移除逗号并转换为数字
                amount_num = float(original_amount.replace(',', ''))
                
                # 应用比例并四舍五入取整
                new_amount = round(amount_num * ratio)
                
                # 更新items中的金额
                self.items[row]['amount'] = str(new_amount)
                self.items[row]['modified'] = True
                
                # 记录修改
                if row not in [m['row'] for m in self.modified_items]:
                    self.modified_items.append({
                        'row': row,
                        'item': self.items[row]
                    })
                
                # 更新表格显示
                self.table.item(row, 3).setText(str(new_amount))
                self.table.item(row, 4).setText('✓ 已修改')
                self.table.item(row, 4).setForeground(Qt.blue)
                
                modified_count += 1
                
            except Exception as e:
                print(f'修改第 {row + 1} 项金额失败: {str(e)}')
                continue
        
        # 启用保存和恢复按钮
        if modified_count > 0:
            self.btn_save.setEnabled(True)
            self.btn_batch_reset.setEnabled(True)
            self.statusBar().showMessage(f'已批量{action_text} {modified_count} 项金额（{percent}%）')
            QMessageBox.information(
                self, '批量修改完成',
                f'成功修改 {modified_count} 个商品的金额\n'
                f'{action_text}百分比: {percent}%\n'
                f'请点击"💾 保存修改"按钮保存到PDF'
            )
        else:
            QMessageBox.warning(self, '提示', '没有可修改的金额')
    
    def batch_reset_amounts(self):
        """恢复所有商品的原始金额"""
        reply = QMessageBox.question(
            self, '确认恢复',
            '确定要恢复所有商品的原始金额吗？\n所有修改将被撤销。',
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No
        )
        
        if reply != QMessageBox.Yes:
            return
        
        # 恢复原始金额
        reset_count = 0
        for row, original_amount in self.original_amounts.items():
            if row < len(self.items):
                self.items[row]['amount'] = original_amount
                self.items[row]['modified'] = False
                
                # 更新表格显示
                if self.table.item(row, 3):
                    self.table.item(row, 3).setText(original_amount)
                if self.table.item(row, 4):
                    self.table.item(row, 4).setText('未修改')
                    self.table.item(row, 4).setForeground(Qt.black)
                
                reset_count += 1
        
        # 清空修改记录
        self.modified_items = []
        
        # 禁用相关按钮
        self.btn_batch_reset.setEnabled(False)
        if not self.modified_items:
            self.btn_save.setEnabled(False)
        
        self.statusBar().showMessage(f'已恢复 {reset_count} 项原始金额')
        QMessageBox.information(self, '恢复完成', f'已恢复 {reset_count} 个商品的原始金额')
    
    def closeEvent(self, event):
        """关闭窗口事件"""
        if self.doc:
            self.doc.close()
        event.accept()

