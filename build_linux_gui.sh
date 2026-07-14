#!/bin/bash
# PhotoManager GUI 版 Linux 构建脚本
#
# 在 Linux 上执行此脚本构建原生 GUI 可执行文件
# 用法: ./build_v31_gui.sh
#
# 前置条件:
#   - Python 3.10+
#   - pip
#   - 基本编译工具 (build-essential)
#   - Qt6 运行时 (apt install qt6-base-dev)

set -e

echo "========================================"
echo "  PhotoManager GUI Linux 构建脚本 v3.1"
echo "========================================"

# 检查 Python
if ! command -v python3 &> /dev/null; then
    echo "错误: 未找到 python3，请先安装 Python 3.10+"
    exit 1
fi

PYTHON=python3
echo "Python: $($PYTHON --version)"

# 安装系统依赖（如果是 Debian/Ubuntu）
if command -v apt-get &> /dev/null; then
    echo "安装系统依赖..."
    sudo apt-get update -qq
    sudo apt-get install -y -qq python3-pip python3-dev build-essential \
        libgl1-mesa-glx libglib2.0-0 qt6-base-dev libqt6gui6 libqt6widgets6 \
        libqt6webenginecore6 libqt6webenginewidgets6 2>/dev/null || true
fi

# 安装 Python 依赖（使用国内镜像）
echo "安装 Python 依赖..."
PIP_MIRROR="-i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com"
$PYTHON -m pip install --upgrade pip -q $PIP_MIRROR
$PYTHON -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu -q
$PYTHON -m pip install -r requirements.txt -q $PIP_MIRROR
$PYTHON -m pip install pyinstaller -q $PIP_MIRROR6 2>/dev/null || true
fi

# 安装 Python 依赖
echo "安装 Python 依赖..."
$PYTHON -m pip install --upgrade pip -q
$PYTHON -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu -q
$PYTHON -m pip install -r requirements.txt -q
$PYTHON -m pip install pyinstaller -q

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
