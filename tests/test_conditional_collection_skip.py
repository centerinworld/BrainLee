"""Prove importorskip keeps a file collectible when its dependency exists."""

from pathlib import Path
import subprocess
import sys


def test_importorskip_file_is_collected_with_tmp_path_dependency(tmp_path: Path):
    (tmp_path / "fake_dependency.py").write_text("VALUE = 1\n", encoding="utf-8")
    test_file = tmp_path / "test_optional.py"
    test_file.write_text(
        "import sys\n"
        "sys.path.insert(0, %r)\n"
        "import pytest\n"
        "pytest.importorskip('fake_dependency', reason='dependency absent')\n"
        "def test_present(): assert True\n" % str(tmp_path),
        encoding="utf-8",
    )
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "--co", str(test_file)],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 test collected" in result.stdout
