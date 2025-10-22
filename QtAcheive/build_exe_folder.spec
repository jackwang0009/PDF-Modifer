# -*- mode: python ; coding: utf-8 -*-

block_cipher = None

from PyInstaller.utils.hooks import (
    collect_submodules,
    collect_dynamic_libs,
    collect_data_files,
)

_pymupdf_bins = collect_dynamic_libs('pymupdf')
_pymupdf_datas = collect_data_files('pymupdf')
_hidden_auto = collect_submodules('pymupdf') + collect_submodules('fitz')

# Collect critical Qt bin DLLs for stable rendering on Windows
import os
import PyQt5
_qt_root = os.path.dirname(PyQt5.__file__)
_qt_bin_candidates = [
    os.path.join(_qt_root, 'Qt5', 'bin'),
    os.path.join(_qt_root, 'Qt', 'bin'),
]
_qt_bin_dir = next((p for p in _qt_bin_candidates if os.path.isdir(p)), None)
_qt_required_dlls = ['opengl32sw.dll', 'd3dcompiler_47.dll', 'libEGL.dll', 'libGLESv2.dll']
_qt_bin_dlls = []
if _qt_bin_dir:
    for _name in _qt_required_dlls:
        _src = os.path.join(_qt_bin_dir, _name)
        if os.path.isfile(_src):
            # 将 DLL 放到根目录，以便 Windows DLL 加载器能找到
            _qt_bin_dlls.append((_src, '.'))

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=_pymupdf_bins + _qt_bin_dlls,
    datas=[
        ('fonts', 'fonts'),
    ] + _pymupdf_datas,
    hiddenimports=[
        'PyQt5.QtCore',
        'PyQt5.QtGui',
        'PyQt5.QtWidgets',
        'PyQt5.sip',
        'fitz',
        'pymupdf',
        'ui.main_window',
        'ui.detail_window',
        'pdf_handler',
        'pdf_modifier',
        'tax_form_parser',
        'logger_config',
    ] + _hidden_auto,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=['pyi_rth_qt_plugins.py'],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='PDF编辑器',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='PDF编辑器',
)

