"""Smoke tests for the CapLift installer.

The evaluator (.rsidd/evaluate.py) is the primary gate. These tests
verify basic imports and that the evaluator runs cleanly.
"""

import subprocess
import sys
from pathlib import Path


def test_evaluator_runs():
    """The evaluator must run and exit 0."""
    result = subprocess.run(
        [sys.executable, ".rsidd/evaluate.py"],
        cwd=Path(__file__).parent.parent,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        # Print full evaluator output so we can see which checks failed
        print("\n" + "="*60)
        print("EVALUATOR STDOUT:")
        print("="*60)
        print(result.stdout)
        if result.stderr:
            print("\n" + "="*60)
            print("EVALUATOR STDERR:")
            print("="*60)
            print(result.stderr)
        print("="*60)
    assert result.returncode == 0, f"Evaluator failed: {result.stderr}"
    assert "SCORE: 100" in result.stdout, f"Score not 100: {result.stdout}"


def test_tui_imports():
    """tui.py must import without errors."""
    result = subprocess.run(
        [sys.executable, "-c", "import tui"],
        cwd=Path(__file__).parent.parent,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"tui.py import failed: {result.stderr}"


def test_caplift_setup_imports():
    """caplift_setup.py must import without errors."""
    result = subprocess.run(
        [sys.executable, "-c", "import caplift_setup"],
        cwd=Path(__file__).parent.parent,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"caplift_setup.py import failed: {result.stderr}"


def test_themes_module():
    """themes.py must have 12 themes."""
    result = subprocess.run(
        [sys.executable, "-c", "import themes; assert len(themes.THEMES) == 12"],
        cwd=Path(__file__).parent.parent,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, f"themes.py check failed: {result.stderr}"