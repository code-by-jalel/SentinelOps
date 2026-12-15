import os
import sys

HERE = os.path.dirname(__file__)
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
for p in (os.path.join(ROOT, "scripts"), os.path.join(ROOT, "infrastructure"), ROOT):
    if p not in sys.path:
        sys.path.insert(0, p)
