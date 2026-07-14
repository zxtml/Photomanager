#!/bin/bash
# PhotoManager GUI 版 macOS 构建脚本
#
# 在 macOS 上执行此脚本构建原生 GUI 可执行文件
# 用法: ./build_v31_gui.sh
#
# 前置条件:
#   - Python 3.10+ (建议用 Homebrew: brew install python)
#   - pip
#   - Xcode Command Line Tools (xcode-select --install)

set -e

echo "========================================"
echo "  PhotoManager GUI macOS 构建脚本 v3.1"
echo "========================================"

# 检查 Python
if ! command -v python3 &> /dev/null; then
    echo "错误: 未找到 python3"
    echo "请安装: brew install python"
    exit 1
fi

PYTHON=python3
echo "Python: $($PYTHON --version)"

# 检查 Xcode Command Line Tools
if ! xcode-select -p &> /dev/null; then
    echo "安装 Xcode Command Line Tools..."
    xcode-select --install
    echo "请等待 Xcode 工具安装完成后重新运行此脚本"
    exit 1
fi

# 安装 Python 依赖（使用国内镜像）
echo "安装 Python 依赖..."
PIP_MIRROR="-i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com"
$PYTHON -m pip install --upgrade pip -q $PIP_MIRROR
$PYTHON -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu -q
$PYTHON -m pip install -r requirements.txt -q $PIP_MIRROR
$PYTHON -m pip install pyinstaller -q $PIP_MIRROR

# 构建 GUI 版
echo "构建 GUI 版可执行文件..."
$PYTHON -m PyInstaller PhotoManager.spec --noconfirm --distpath dist_v31 --workpath build_v31

echo ""
echo "========================================"
echo "  构建完成!"
echo "========================================"
echo ""
echo "  可执行文件: dist_v31/PhotoManager/PhotoManager"
echo "  启动命令:   ./dist_v31/PhotoManager/PhotoManager"
echo ""
echo "  如需创建 .app 包:"
echo "  mkdir -p dist_v31/PhotoManager.app/Contents/MacOS"
echo "  cp -r dist_v31/PhotoManager/* dist_v31/PhotoManager.app/Contents/MacOS/"
echo ""
