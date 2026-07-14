"""blake2b 流式哈希计算模块。

64KB 分块读取文件，避免大文件一次性载入内存。
"""

import hashlib
from pathlib import Path

from config import HASH_CHUNK_SIZE
from utils.logger import get_logger

logger = get_logger(__name__)


class HashCalculator:
    """blake2b 哈希计算器。

    以 64KB 分块读取文件流式计算 blake2b 哈希值，
    返回十六进制字符串。
    """

    @staticmethod
    def calculate(file_path: str | Path) -> str | None:
        """计算文件的 blake2b 哈希值。

        以 64KB 分块读取文件，避免大文件一次性载入内存。

        Args:
            file_path: 文件路径。

        Returns:
            blake2b 哈希值的十六进制字符串，失败返回 None。
        """
        path_str = str(file_path)
        try:
            hasher = hashlib.blake2b(digest_size=32)
            with open(path_str, "rb") as f:
                while True:
                    chunk = f.read(HASH_CHUNK_SIZE)
                    if not chunk:
                        break
                    hasher.update(chunk)
            hash_hex: str = hasher.hexdigest()
            logger.debug("哈希计算完成: %s -> %s", path_str, hash_hex[:16] + "...")
            return hash_hex
        except OSError as exc:
            logger.error("哈希计算失败: %s, %s", path_str, exc)
            return None
        except Exception as exc:
            logger.error("哈希计算异常: %s, %s", path_str, exc)
            return None
