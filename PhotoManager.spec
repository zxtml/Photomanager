# -*- mode: python ; coding: utf-8 -*-
"""PhotoManager PyInstaller spec 文件。

支持双模式打包：
  GUI 模式（默认）: PyQt6 桌面应用，无控制台窗口
  Web 模式: Flask Web 服务，带控制台（NAS 后台运行）

用法:
  # GUI 版（Win/Linux/Mac）
  pyinstaller PhotoManager.spec

  # Web 版（Linux NAS）
  PHOTOMANAGER_BUILD_MODE=web pyinstaller PhotoManager.spec
"""

import os
import sys
from pathlib import Path

# 项目根目录
PROJECT_ROOT = Path(os.path.dirname(os.path.abspath(SPEC)))

# 构建模式: gui（默认）或 web
BUILD_MODE = os.environ.get("PHOTOMANAGER_BUILD_MODE", "gui")
IS_WEB = (BUILD_MODE == "web")

# 公共数据文件
datas = [
    (str(PROJECT_ROOT / "resources" / "themes.json"), "resources"),
    (str(PROJECT_ROOT / "resources" / "icon.ico"), "resources"),
    (str(PROJECT_ROOT / "resources" / "icon.png"), "resources"),
]

# 二进制文件（DLL等）
binaries = []

# Web 前端资源
web_dir = PROJECT_ROOT / "resources" / "web"
if web_dir.exists():
    datas.append((str(web_dir), "resources/web"))

# 公共隐式导入
hiddenimports = [
    "PIL", "PIL.Image", "PIL.ImageDraw", "PIL.ImageFont", "PIL.ImageOps",
    "cv2", "cv2.data", "numpy", "rawpy", "exifread", "colorthief", "pillow_heif",
    "imageio", "watchdog",
    "reverse_geocoder",
    "select", "selectors",  # Python 标准库（multiprocessing 依赖）
]

# v2.6 自动打标模型 — 使用 collect_all 正确打包 DLL+数据+子模块
try:
    from PyInstaller.utils.hooks import collect_all
    for pkg in ["torch", "torchvision", "ultralytics", "mediapipe", "sep"]:
        try:
            pkg_datas, pkg_binaries, pkg_hidden = collect_all(pkg)
            datas += pkg_datas
            binaries += pkg_binaries
            hiddenimports += pkg_hidden
        except Exception as exc:
            print(f"WARNING: collect_all({pkg}) failed: {exc}")
    # clip 包
    try:
        clip_datas, clip_binaries, clip_hidden = collect_all("clip")
        datas += clip_datas
        binaries += clip_binaries
        hiddenimports += clip_hidden
    except Exception:
        pass
except Exception:
    pass

# 收集 cv2 数据文件（Haar 级联 XML）
try:
    from PyInstaller.utils.hooks import collect_data_files
    datas += collect_data_files("cv2")
except Exception:
    pass

# 排除模块
excludes = ["matplotlib", "scipy", "pandas", "tkinter", "pytest"]

if IS_WEB:
    # === Web 模式 ===
    entry = str(PROJECT_ROOT / "web_main.py")
    name = "PhotoManagerWeb"
    console = True
    hiddenimports += [
        "flask", "flask.json", "flask.helpers", "flask.app", "flask.blueprints",
        "waitress", "waitress.server", "waitress.adjustments",
        "jinja2", "jinja2.ext", "jinja2.loaders",
        "werkzeug", "werkzeug.routing", "werkzeug.exceptions", "werkzeug.serving",
        "click", "itsdangerous", "blinker",
        "reverse_geocoder",
    ]
    # 收集 Flask/Jinja2 数据文件
    try:
        from PyInstaller.utils.hooks import collect_data_files, collect_submodules
        datas += collect_data_files("flask")
        datas += collect_data_files("jinja2")
        datas += collect_data_files("werkzeug")
        datas += collect_data_files("click")
        datas += collect_data_files("reverse_geocoder")
        hiddenimports += collect_submodules("flask")
        hiddenimports += collect_submodules("jinja2")
        hiddenimports += collect_submodules("werkzeug")
    except Exception:
        pass
    # 排除 PyQt6/qtawesome（Web 版不需要）
    excludes += ["PyQt6", "PyQt6.QtCore", "PyQt6.QtGui", "PyQt6.QtWidgets",
                 "qtawesome", "qtawesome.iconic_font", "PyQt6.QtWebEngineWidgets",
                 "PyQt6.QtWebEngineCore"]
else:
    # === GUI 模式 ===
    entry = str(PROJECT_ROOT / "main.py")
    name = "PhotoManager"
    console = False
    hiddenimports += [
        "PyQt6", "PyQt6.QtCore", "PyQt6.QtGui", "PyQt6.QtWidgets",
        "PyQt6.QtWebEngineWidgets", "PyQt6.QtWebEngineCore",
        "qtawesome", "qtawesome.iconic_font",
        "jinja2",
    ]
    # qtawesome + reverse_geocoder 字体/数据
    try:
        from PyInstaller.utils.hooks import collect_data_files
        datas += collect_data_files("qtawesome")
        datas += collect_data_files("reverse_geocoder")
    except Exception:
        pass
    # Windows 特定
    if sys.platform == "win32":
        hiddenimports += ["winrt", "winrt.windows.graphics.imaging",
                          "winrt.windows.storage"]

# Analysis
a = Analysis(
    [entry],
    pathex=[str(PROJECT_ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

# PYZ — 使用 a.pure + a.zipped_data 确保完整
pyz = PYZ(a.pure, a.zipped_data)

# EXE — 标准位置参数格式
exe_params = dict(
    name=name,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=console,
)

if not IS_WEB:
    icon_path = PROJECT_ROOT / "resources" / "icon.ico"
    if icon_path.exists():
        exe_params["icon"] = str(icon_path)

exe = EXE(pyz, a.scripts, [], exclude_binaries=True, **exe_params)

# COLLECT（目录模式）
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name=name,
)
