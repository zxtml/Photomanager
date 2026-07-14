# Dockerfile — 在 Windows 上用 Docker 构建 Linux 版 PhotoManager
#
# 用法:
#   docker build -t photomanager-builder .
#   docker run --rm -v "$(pwd)/dist_linux:/app/dist_linux" photomanager-builder
#
# 构建完成后，Linux 可执行文件在 dist_linux/ 目录下

FROM python:3.12-slim

# 安装系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libgl1-mesa-glx \
    libglib2.0-0 \
    qt6-base-dev \
    libqt6gui6 \
    libqt6widgets6 \
    libqt6webenginecore6 \
    libqt6webenginewidgets6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先复制依赖文件
COPY requirements.txt .
COPY clip-main/ ./clip-main/

# 安装 Python 依赖
RUN pip install --no-cache-dir torch torchvision --index-url https://download.pytorch.org/whl/cpu
RUN pip install --no-cache-dir -r requirements.txt
RUN pip install --no-cache-dir pyinstaller

# 复制项目代码
COPY . .

# 构建
RUN python -m PyInstaller PhotoManager.spec --noconfirm --distpath dist_linux --workpath build_linux

# 输出路径
CMD ["echo", "构建完成: dist_linux/PhotoManager/PhotoManager"]
