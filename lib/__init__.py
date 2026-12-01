# -*- coding: utf-8 -*-
"""KTool shared library package."""

import os
import sys

_LIB_ROOT = os.path.dirname(os.path.abspath(__file__))
if _LIB_ROOT not in sys.path:
    sys.path.insert(0, _LIB_ROOT)
