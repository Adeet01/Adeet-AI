# -*- mode: python ; coding: utf-8 -*-
block_cipher = None
a = Analysis(
    ['installer_wizard.py'],
    pathex=[r'C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant'],
    binaries=[],
    datas=[
        (r'C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant\payload.zip', '.'),
        (r'C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant\app.ico', '.')
    ],
    hiddenimports=['tkinter', 'tkinter.ttk', 'tkinter.messagebox', 'tkinter.filedialog'],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
    noarchive=False,
)
pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='AdeetAI_Setup',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    icon=r'C:\Users\ADEET\.gemini\antigravity\scratch\jarvis-ai-assistant\app.ico',
)
