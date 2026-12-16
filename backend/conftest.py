import os
import sys
from pathlib import Path

# Keep automated pytest runs deterministic and isolated from live .env API keys
os.environ["NEUAURA_MODE"] = "demo"
os.environ["ALLOW_DEMO_AUTH"] = "true"
os.environ["SARVAM_API_KEY"] = ""
os.environ["GEMINI_API_KEY"] = ""
os.environ["OPENAI_API_KEY"] = ""

backend_dir = Path(__file__).resolve().parent
pylibs_dir = backend_dir / ".pylibs"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))
if pylibs_dir.exists() and str(pylibs_dir) not in sys.path:
    sys.path.append(str(pylibs_dir))
