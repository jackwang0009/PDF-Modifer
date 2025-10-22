import sys
import os
import traceback
from PyQt5.QtWidgets import QApplication, QMessageBox, QStyleFactory, QWidget
from PyQt5 import QtCore

print("=" * 50)
print("PDF编辑器启动")
print("=" * 50)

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
        print("1. 设置工作目录...")
        base_dir = get_base_dir()
        os.chdir(base_dir)
        print(f"   base_dir: {base_dir}")
        print(f"   cwd: {os.getcwd()}")
        
        print("\n2. 创建日志目录...")
        log_dir = os.path.join(base_dir, 'logs')
        os.makedirs(log_dir, exist_ok=True)
        print(f"   log_dir: {log_dir}")
        
        print("\n3. 写入启动日志...")
        log_file = os.path.join(log_dir, 'startup.log')
        with open(log_file, 'w', encoding='utf-8') as f:
            f.write(f"程序启动\n")
            f.write(f"基础目录: {base_dir}\n")
            f.write(f"Python版本: {sys.version}\n")
            f.write(f"工作目录: {os.getcwd()}\n")
        print("   ✓ 启动日志写入成功")

        print("\n4. 设置 Qt 属性（DPI/OpenGL）...")
        try:
            QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_DisableHighDpiScaling)
            QtCore.QCoreApplication.setAttribute(QtCore.Qt.AA_UseSoftwareOpenGL)
            QApplication.setDesktopSettingsAware(False)
            print("   ✓ Qt 属性设置成功")
        except Exception as e:
            print(f"   ✗ Qt 属性设置失败: {e}")

        print("\n5. 创建 QApplication...")
        app = QApplication(sys.argv)
        app.setApplicationName("PDF编辑器")
        app.setOrganizationName("PDFEditor")
        print("   ✓ QApplication 创建成功")
        
        print("\n6. 设置 Fusion 样式...")
        try:
            app.setStyle(QStyleFactory.create('Fusion'))
            print("   ✓ Fusion 样式设置成功")
        except Exception as e:
            print(f"   ✗ Fusion 样式设置失败: {e}")

        print("\n7. 最小窗口冒烟测试...")
        _probe = QWidget()
        _probe.resize(200, 100)
        _probe.show()
        app.processEvents()
        _probe.close()
        print("   ✓ 冒烟测试成功")

        print("\n8. 延迟导入 MainWindow...")
        from ui.main_window import MainWindow
        print("   ✓ MainWindow 导入成功")
        
        print("\n9. 创建 MainWindow...")
        window = MainWindow()
        print("   ✓ MainWindow 创建成功")
        
        print("\n10. 显示主窗口...")
        window.show()
        print("   ✓ 主窗口显示成功")
        
        print("\n11. 进入事件循环...")
        print("窗口已打开，关闭窗口后程序将退出。")
        
        with open(log_file, 'a', encoding='utf-8') as f:
            f.write("进入事件循环\n")
        
        sys.exit(app.exec_())
        
    except Exception as e:
        error_msg = f"程序启动失败:\n{str(e)}\n\n详细信息:\n{traceback.format_exc()}"
        print("\n" + "=" * 50)
        print("发生错误:")
        print("=" * 50)
        print(error_msg)
        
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
        
        input("\n按回车退出...")
        sys.exit(1)

if __name__ == '__main__':
    main()
