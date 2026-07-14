#!/bin/bash
# PhotoManager 全平台构建指南 v2.6
# ============================================
#
# PyInstaller 不支持交叉编译，必须在各平台上分别构建。
#
# ┌──────────────────────────────────────────────────┐
# │  当前机器: Windows                               │
# │  Windows 版: 已在 dist_v26_final/ 生成           │
# │  Linux/macOS 版: 需要在对应系统上运行脚本         │
# └──────────────────────────────────────────────────┘
#
# 方式一: 直接在 Linux/macOS 上构建
# ===================================
# 1. 把项目代码拷到 Linux/macOS 机器
# 2. 运行对应脚本:
#
#    Linux GUI:  ./build_linux_gui.sh
#    Linux NAS:  ./build_nas.sh
#    macOS GUI:  ./build_macos_gui.sh
#
# 方式二: 在 Windows 上用 Docker 构建 Linux 版
# ==============================================
# 1. 安装 Docker Desktop
# 2. 运行:
#    docker build -t photomanager-builder .
#    docker run --rm -v "$(pwd)/dist_linux:/app/dist_linux" photomanager-builder
# 3. Linux 可执行文件在 dist_linux/ 目录
#
# 构建产物
# ============================================
# Windows GUI:  dist_v26_final/PhotoManager/PhotoManager.exe
# Windows Web:  dist_web_v26_final/PhotoManagerWeb/PhotoManagerWeb.exe
# Linux GUI:    dist_linux/PhotoManager/PhotoManager
# Linux NAS:    dist_nas/PhotoManagerWeb/PhotoManagerWeb
# macOS GUI:    dist_macos/PhotoManager/PhotoManager
#
# 所有版本功能一致，包含:
# - 五层自动打标 (YOLOv8 + CLIP + MediaPipe + SEP + 规则)
# - GPS 地理分类 + 地图视图
# - 颜色/直方图/时间分类
# - Web 管理界面 (仅 Web/NAS 版)
# - 未标注分类
# - 模型依赖检测安装
#
echo "请阅读本文件顶部的说明进行各平台构建"
