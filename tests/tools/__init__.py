# Tests of the build tooling in tools/. Python 3.11+ only (not run on 2.7).
# Make tools/ importable, so the tests can `import wotmod`.
import os
import sys

_TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                      'tools')
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)
