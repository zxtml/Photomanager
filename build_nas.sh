#!/bin/bash
# PhotoManager Web 版 Linux NAS 构建脚本 v3.1
#
# 在 Linux NAS 上执行此脚本构建原生 Web 可执行文件
# 用法: ./build_web_v31.sh
#
# 前置条件:
#   - Python 3.10+
#   - pip
#   - 基本编译工具 (build-essential)

set -e

echo "========================================"
echo "  PhotoManager Web NAS 构建脚本 v3.1"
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
    sudo apt-get install -y -qq python3-pip python3-dev build-essential libgl1-mesa-glx libglib2.0-0 2>/dev/null || true
fi

# 安装 Python 依赖（使用国内镜像）
echo "安装 Python 依赖..."
PIP_MIRROR="-i https://mirrors.aliyun.com/pypi/simple/ --trusted-host mirrors.aliyun.com"
$PYTHON -m pip install --upgrade pip -q $PIP_MIRROR
$PYTHON -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu -q
$PYTHON -m pip install -r requirements.txt -q $PIP_MIRROR
$PYTHON -m pip install flask waitress pyinstaller -q $PIP_MIRROR

# 构建 Web 版
echo "构建 Web 版可执行文件..."
PHOTOMANAGER_BUILD_MODE=web $PYTHON -m PyInstaller PhotoManager.spec --noconfirm --distpath dist_web_v31 --workpath build_web_v31

echo ""
echo "========================================"
echo "  构建完成!"
echo "========================================"
echo ""
echo "  可执行文件: dist_web_v31/PhotoManagerWeb/PhotoManagerWeb"
echo "  启动命令:   ./dist_web_v31/PhotoManagerWeb/PhotoManagerWeb --host 0.0.0.0 --port 8000"
echo "  浏览器访问: http://<NAS-IP>:8000"
echo ""
echo "  可选: 设置开机自启"
echo "  sudo cp dist_web_v31/PhotoManagerWeb /opt/photomanager -r"
echo "  然后创建 systemd 服务文件"
echo ""
