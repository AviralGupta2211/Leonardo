import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.skipif(not shutil.which("c++"), reason="requires C++17")
def test_halo_integral(tmp_path):
    binary = tmp_path / "halo_integral_test"
    source = ROOT / "experiments" / "halo_integral_test.cpp"
    subprocess.run(["c++", "-O2", "-std=c++17", str(source), "-o", str(binary)], check=True)
    subprocess.run([binary], check=True)
