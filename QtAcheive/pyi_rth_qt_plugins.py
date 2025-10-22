import os
import sys

# Ensure Qt platform plugins are discoverable at runtime for both one-file and one-folder builds.
def _set_qt_plugin_path():
    if getattr(sys, 'frozen', False):
        base_dir = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))

    candidate_roots = [
        base_dir,
        os.path.join(base_dir, '_internal'),  # PyInstaller COLLECT layout
    ]

    plugins_dir = None
    for root in candidate_roots:
        for qt_dir_name in ('Qt5', 'Qt'):
            candidate = os.path.join(root, 'PyQt5', qt_dir_name, 'plugins')
            if os.path.isdir(candidate):
                plugins_dir = candidate
                break
        if plugins_dir:
            break

    if plugins_dir:
        os.environ.setdefault('QT_PLUGIN_PATH', plugins_dir)
        os.environ.setdefault('QT_QPA_PLATFORM_PLUGIN_PATH', os.path.join(plugins_dir, 'platforms'))
        os.environ.setdefault('QT_QPA_PLATFORM', 'windows')
        # Force software rendering to avoid native GPU driver crashes
        os.environ.setdefault('QT_OPENGL', 'software')

    # Ensure Qt bin dir is in PATH for dependent DLLs (libEGL, libGLESv2, D3DCompiler)
    qt_bin_dir = None
    for root in candidate_roots:
        for qt_dir_name in ('Qt5', 'Qt'):
            cand = os.path.join(root, 'PyQt5', qt_dir_name, 'bin')
            if os.path.isdir(cand):
                qt_bin_dir = cand
                break
        if qt_bin_dir:
            break
    if qt_bin_dir:
        os.environ['PATH'] = qt_bin_dir + os.pathsep + os.environ.get('PATH', '')

_set_qt_plugin_path()


# Improve DLL discovery for extension modules like PyMuPDF and OpenSSL.
def _add_dll_search_paths():
    def add_path(path: str):
        if not path or not os.path.isdir(path):
            return
        # Prepend to PATH so Windows loader can find dependent DLLs
        os.environ['PATH'] = path + os.pathsep + os.environ.get('PATH', '')
        # On Windows 10 2004+, also call add_dll_directory for reliability
        try:
            if hasattr(os, 'add_dll_directory'):
                os.add_dll_directory(path)
        except Exception:
            pass
    if getattr(sys, 'frozen', False):
        base_dir = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
        internal_dir = os.path.join(base_dir, '_internal')
        candidate_dirs = [
            base_dir,
            internal_dir,
            os.path.join(base_dir, 'pymupdf'),
            os.path.join(internal_dir, 'pymupdf'),
        ]
        for d in candidate_dirs:
            add_path(d)

_add_dll_search_paths()



