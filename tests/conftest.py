# tests/conftest.py
"""Test configuration to ensure src is on import path."""
import sys
import os

# Add the project's src directory to sys.path so that `import mt5_stream` works.
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
src_path = os.path.join(project_root, "src")
if src_path not in sys.path:
    sys.path.insert(0, src_path)
