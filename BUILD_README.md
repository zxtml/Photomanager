# PhotoManager 打包构建说明

## 快速构建

在目标平台上执行：

```bash
# 1. 安装依赖
pip install -r requirements.txt
pip install pyinstaller

# 2. 构建
python build.py --clean
```

构建产物在 `dist/PhotoManager/` 目录下。

## 各平台说明

### Windows
- 产物: `dist/PhotoManager/PhotoManager.exe` + `_internal/` 目录
- 将整个 `dist/PhotoManager/` 文件夹打包为 zip 即可分发
- 双击 `PhotoManager.exe` 运行，无命令行窗口
- **已构建完成** ✅ (281 MB)

### Linux
- 产物: `dist/PhotoManager/PhotoManager` + `_internal/` 目录
- 需要在 Linux 上运行 `python build.py` 构建
- 可能需要安装系统依赖: `sudo apt install libgl1-mesa-glx libglib2.0-0`
- 打包为 tar.gz 分发: `tar czf PhotoManager-linux.tar.gz -C dist PhotoManager`

### macOS
- 产物: `dist/PhotoManager.app` (应用包)
- 需要在 macOS 上运行 `python build.py` 构建
- 打包为 zip 分发: `cd dist && zip -r PhotoManager-macos.zip PhotoManager.app`

## 分发须知

- 可执行文件已包含所有 Python 运行时和依赖库，**无需安装 Python**
- 文件较大（~280MB）是因为包含 PyQt6 + OpenCV + Pillow 等大型库
- 首次运行会创建用户数据目录: `~/.photomanager/`
- 数据目录包含: 数据库、缩略图缓存、日志、设置文件
