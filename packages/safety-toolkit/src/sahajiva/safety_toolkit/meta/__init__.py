# SPDX-License-Identifier: Apache-2.0
"""Marker module of the ``sahajiva-safety-toolkit`` distribution.

The distribution holds no code of its own; installing it installs the
evaluators and, through extras, the optional packages. This module exists so
the wheel is importable and typed.
"""

from __future__ import annotations

from importlib.metadata import version

__all__ = ["__version__"]

__version__ = version("sahajiva-safety-toolkit")
