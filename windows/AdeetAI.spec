# -*- mode: python ; coding: utf-8 -*-

import os
import sys
from PyInstaller.utils.hooks import collect_submodules, collect_data_files

block_cipher = None
project_dir = os.path.abspath(SPECPATH)
if project_dir not in sys.path:
    sys.path.insert(0, project_dir)

datas = [
    (os.path.join(project_dir, 'ui', 'templates'), os.path.join('ui', 'templates')),
    (os.path.join(project_dir, 'ui', 'static', 'css'), os.path.join('ui', 'static', 'css')),
    (os.path.join(project_dir, 'ui', 'static', 'img'), os.path.join('ui', 'static', 'img')),
    (os.path.join(project_dir, 'ui', 'static', 'assets'), os.path.join('ui', 'static', 'assets')),
    (os.path.join(project_dir, 'ui', 'static', 'js'), os.path.join('ui', 'static', 'js')),
    (os.path.join(project_dir, 'src'), 'src'),
    (os.path.join(project_dir, 'ui', 'static', 'favicon.ico'), os.path.join('ui', 'static')),
    (os.path.join(project_dir, 'ui', 'static', 'manifest.json'), os.path.join('ui', 'static')),
    (os.path.join(project_dir, 'ui', 'static', 'sw.js'), os.path.join('ui', 'static')),
    (os.path.join(project_dir, 'skills'), 'skills'),
    (os.path.join(project_dir, 'data'), 'data'),
    (os.path.join(project_dir, 'agent', 'system_prompt.md'), 'agent'),
    (os.path.join(project_dir, 'app.ico'), '.'),
] + collect_data_files('faster_whisper') + collect_data_files('_sounddevice_data')

hiddenimports = [
    'flask',
    'jinja2',
    'werkzeug',
    'psutil',
    'requests',
    'httpx',
    'bs4',
    'PIL',
    'openpyxl',
    'docx',
    'pptx',
    'reportlab',
    'speech_recognition',
    'pythoncom',
    'win32com.client',
    'win32cred',
    'edge_tts',
    'faster_whisper',
    'sounddevice',
    '_sounddevice_data',
    'onnxruntime',
    'pycaw',
    'comtypes',
    'chromadb',
    'sqlite3',
    'hashlib',
    'secrets',
    'PyQt6',
    'PyQt6.QtWidgets',
    'PyQt6.QtWebEngineWidgets',
    'PyQt6.QtCore',
    'PyQt6.QtGui',
    'firebase_admin',
    'firebase_admin.auth',
    'firebase_admin.credentials',
    'firebase_admin.exceptions',
    'google.auth',
    'google.auth.transport.requests',
    'google.oauth2',
    'google.oauth2.id_token',
    'cachetools',
    'cryptography',
    'winocr',
] + collect_submodules('core') + collect_submodules('agent') + collect_submodules('agent.tools') + collect_submodules('firebase_admin') + collect_submodules('google.auth') + collect_submodules('google.oauth2')

a = Analysis(
    ['main.py'],
    pathex=[project_dir],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['matplotlib', 'scipy', 'tkinter.test'],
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
    name='AdeetAI',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(project_dir, 'app.ico'),
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='AdeetAI',
)
