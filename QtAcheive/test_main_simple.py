import sys
import os
import traceback
from PyQt5.QtWidgets import QApplication, QMessageBox, QStyleFactory, QWidget
from PyQt5 import QtCore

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

def main():
    try:
        # 设置工作目录
        base_dir = get_base_dir()
        os.chdir(base_dir)
        
        # 创建日志目录
        log_dir = os.path.join(base_dir, 'logs')
        os.makedirs(log_dir, exist_ok=True)
        
        # 写入启动日志
        log_file = os.path.join(log_dir, 'startup.log')
        with open(log_file, 'w', encoding='utf-8') as f:
            f.write(f"程序启动\n")
            f.write(f"基础目录: {base_dir}\n")
            f.write(f"Python版本: {sys.version}\n")
            f.write(f"工作目录: {os.getcwd()}\n")

        # 设置 Qt 属性
        try:
            QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_DisableHighDpiScaling)
            QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_UseSoftwareOpenGL)
            QApplication.setDesktopSettingsAware(False)
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write("Qt 属性设置成功\n")
        except Exception as e:
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(f"Qt 属性设置失败: {e}\n")

        # 创建 QApplication
        app = QApplication(sys.argv)
        app.setApplicationName("PDFModifier")
        app.setOrganizationName("PDFModifier")
        
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write("QApplication 创建成功\n")
        
        # 设置 Fusion 样式
        try:
            app.setStyle(QStyleFactory.create('Fusion'))
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write("Fusion 样式设置成功\n")
        except Exception as e:
            with open(log_file, 'a', encoding='utf-8') as f:
                f.write(f"Fusion 样式设置失败: {e}\n")

        # 延迟导入主窗口
        from ui.main_window import MainWindow
        
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write("MainWindow 导入成功\n")
        
        # 创建并显示主窗口
        window = MainWindow()
        
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write("MainWindow 创建成功\n")
        
        window.show()
        
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write("主窗口显示成功\n")
            f.write("进入事件循环\n")
        
        sys.exit(app.exec_())
        
    except Exception as e:
        error_msg = f"程序启动失败:\n{str(e)}\n\n详细信息:\n{traceback.format_exc()}"
        
        # 写入错误日志
        try:
            base_dir = get_base_dir()
            log_file = os.path.join(base_dir, 'logs', 'error.log')
            os.makedirs(os.path.dirname(log_file), exist_ok=True)
            with open(log_file, 'w', encoding='utf-8') as f:
                f.write(error_msg)
                f.write(f"\nexe: {getattr(sys, 'executable', '')}\n")
                f.write(f"frozen: {getattr(sys, 'frozen', False)}\n")
        except:
            pass
        
        # 显示错误对话框（无控制台时的唯一反馈）
        try:
            app = QApplication(sys.argv)
            QMessageBox.critical(None, "启动错误", error_msg)
        except:
            pass
        
        sys.exit(1)

if __name__ == '__main__':
    main()
