from pathlib import Path
import sys

# Append locally vendored pure-Python packages after system/user site-packages
# so trusted compiled extensions (e.g. SQLAlchemy, numpy) resolve from system Python.
_backend_dir = Path(__file__).resolve().parent.parent
_pylibs_dir = _backend_dir / ".pylibs"
if _pylibs_dir.exists() and str(_pylibs_dir) not in sys.path:
    sys.path.append(str(_pylibs_dir))
