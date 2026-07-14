"""测试 HashCalculator (core/hash_calculator.py)。

测试 blake2b 哈希计算正确性、大文件分块、空文件、不存在文件异常处理。
"""

import hashlib

import pytest

from core.hash_calculator import HashCalculator
from config import HASH_CHUNK_SIZE


class TestHashCalculator:
    """HashCalculator 测试。"""

    def test_calculate_small_file(self, tmp_path):
        """测试小文件哈希计算正确性。"""
        data = b"Hello, PhotoManager!"
        file_path = tmp_path / "small.bin"
        file_path.write_bytes(data)

        result = HashCalculator.calculate(str(file_path))

        expected = hashlib.blake2b(data, digest_size=32).hexdigest()
        assert result == expected
        assert len(result) == 64  # digest_size=32 -> 64 hex chars

    def test_calculate_empty_file(self, tmp_path):
        """测试空文件哈希计算。"""
        file_path = tmp_path / "empty.bin"
        file_path.write_bytes(b"")

        result = HashCalculator.calculate(str(file_path))

        expected = hashlib.blake2b(b"", digest_size=32).hexdigest()
        assert result == expected

    def test_calculate_large_file_chunked(self, tmp_path):
        """测试大文件（超过 64KB 分块）哈希计算正确性。"""
        # 创建超过分块大小的文件
        data = b"\x42" * (HASH_CHUNK_SIZE * 3 + 100)
        file_path = tmp_path / "large.bin"
        file_path.write_bytes(data)

        result = HashCalculator.calculate(str(file_path))

        expected = hashlib.blake2b(data, digest_size=32).hexdigest()
        assert result == expected

    def test_calculate_consistency(self, tmp_path):
        """测试同一文件多次计算结果一致。"""
        data = b"consistent hash test data" * 1000
        file_path = tmp_path / "consistent.bin"
        file_path.write_bytes(data)

        result1 = HashCalculator.calculate(str(file_path))
        result2 = HashCalculator.calculate(str(file_path))

        assert result1 == result2

    def test_calculate_different_files_different_hash(self, tmp_path):
        """测试不同文件产生不同哈希。"""
        file1 = tmp_path / "file1.bin"
        file2 = tmp_path / "file2.bin"
        file1.write_bytes(b"data A")
        file2.write_bytes(b"data B")

        hash1 = HashCalculator.calculate(str(file1))
        hash2 = HashCalculator.calculate(str(file2))

        assert hash1 != hash2

    def test_calculate_nonexistent_file(self):
        """测试不存在的文件返回 None。"""
        result = HashCalculator.calculate("/nonexistent/path/file.bin")
        assert result is None

    def test_calculate_with_path_object(self, tmp_path):
        """测试使用 Path 对象作为参数。"""
        data = b"path object test"
        file_path = tmp_path / "pathobj.bin"
        file_path.write_bytes(data)

        result = HashCalculator.calculate(file_path)

        expected = hashlib.blake2b(data, digest_size=32).hexdigest()
        assert result == expected

    def test_calculate_returns_hex_string(self, tmp_path):
        """测试返回值为十六进制字符串。"""
        file_path = tmp_path / "hex.bin"
        file_path.write_bytes(b"hex test")

        result = HashCalculator.calculate(str(file_path))

        assert isinstance(result, str)
        # 确保只包含十六进制字符
        assert all(c in "0123456789abcdef" for c in result)
        assert len(result) == 64  # blake2b digest_size=32 -> 64 hex chars

    def test_calculate_binary_content(self, tmp_path):
        """测试二进制内容哈希正确性。"""
        # 包含各种字节值
        data = bytes(range(256))
        file_path = tmp_path / "binary.bin"
        file_path.write_bytes(data)

        result = HashCalculator.calculate(str(file_path))

        expected = hashlib.blake2b(data, digest_size=32).hexdigest()
        assert result == expected

    def test_calculate_exact_chunk_boundary(self, tmp_path):
        """测试文件大小恰好为分块大小整数倍。"""
        data = b"\xAA" * HASH_CHUNK_SIZE * 2
        file_path = tmp_path / "boundary.bin"
        file_path.write_bytes(data)

        result = HashCalculator.calculate(str(file_path))

        expected = hashlib.blake2b(data, digest_size=32).hexdigest()
        assert result == expected
