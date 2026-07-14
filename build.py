"""PhotoManager 打包构建脚本。

支持双模式打包：
  GUI 模式（默认）: PyQt6 桌面应用
  Web 模式: Flask Web 服务（NAS 用）

用法:
    python build.py              # 构建 GUI 版
    python build.py --web        # 构建 Web 版
    python build.py --clean      # 清理后构建 GUI 版
    python build.py --web --clean  # 清理后构建 Web 版
"""

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
SPEC_FILE = str(PROJECT_ROOT / "PhotoManager.spec")
DIST_DIR = str(PROJECT_ROOT / "dist")
BUILD_DIR = str(PROJECT_ROOT / "build")


def main():
    is_web = "--web" in sys.argv
    do_clean = "--clean" in sys.argv

    mode = "web" if is_web else "gui"
    plat = "windows" if sys.platform == "win32" else ("macos" if sys.platform == "darwin" else "linux")

    print(f"[build] 模式: {mode} | 平台: {plat}")

    if do_clean:
        exe_name = "PhotoManagerWeb" if is_web else "PhotoManager"
        print(f"[build] 清理旧构建 ({exe_name})...")
        # 只清理对应模式的输出目录，不影响另一个模式
        for d in [BUILD_DIR, os.path.join(DIST_DIR, exe_name)]:
            if os.path.exists(d):
                shutil.rmtree(d)
        # 清理 spec 缓存
        spec_cache = os.path.join(DIST_DIR, f"{exe_name}.exe")
        if os.path.exists(spec_cache):
            os.remove(spec_cache)

    # 设置环境变量
    env = os.environ.copy()
    env["PHOTOMANAGER_BUILD_MODE"] = mode

    cmd = [
        sys.executable, "-m", "PyInstaller",
        SPEC_FILE,
        "--noconfirm",
        "--distpath", DIST_DIR,
        "--workpath", BUILD_DIR,
    ]

    print(f"[build] 运行 PyInstaller...")
    result = subprocess.run(cmd, cwd=str(PROJECT_ROOT), env=env)

    if result.returncode == 0:
        exe_name = "PhotoManagerWeb" if is_web else "PhotoManager"
        if plat == "windows":
            exe_path = os.path.join(DIST_DIR, exe_name, f"{exe_name}.exe")
        elif plat == "macos":
            exe_path = os.path.join(DIST_DIR, exe_name, exe_name)
        else:
            exe_path = os.path.join(DIST_DIR, exe_name, exe_name)

        print(f"\n[build] 构建成功!")
        print(f"[build] 可执行文件: {exe_path}")

        if is_web:
            print(f"[build] Web 服务启动: ./{exe_name} --host 0.0.0.0 --port 8000")
            print(f"[build] 浏览器访问: http://<NAS-IP>:8000")
        else:
            print(f"[build] 双击运行 {exe_name} 即可")
    else:
        print(f"\n[build] 构建失败，返回码: {result.returncode}")
        sys.exit(1)


if __name__ == "__main__":
    main()
