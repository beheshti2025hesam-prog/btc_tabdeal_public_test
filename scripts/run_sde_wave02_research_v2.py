#!/usr/bin/env python3
"""Reproducible, research-only SDE Wave 02 runner."""
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research.sde_wave02_evaluator_v2 import main

if __name__ == "__main__":
    main()
