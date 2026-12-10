"""Older name of wandbild.displays.frame_2022 (ADR 0013), kept for `python -m wandbild.tv_frame pair <tv name>`.

Importing it gives the same module object, so a test that patches `tv_frame.store` patches the adapter's own.
"""
import importlib
import sys

if __name__ == "__main__":
    sys.exit(importlib.import_module("wandbild.displays.frame_2022").main())
sys.modules[__name__] = importlib.import_module("wandbild.displays.frame_2022")
