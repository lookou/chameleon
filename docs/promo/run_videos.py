"""Record both videos and copy them to dist/videos/.

The Volcengine (Doubao) voice key is read only from the VOLC_KEY environment
variable; it is never written to a file. Without it, vidlib falls back to the
macOS voice. Usage, from the repo root:

    VOLC_KEY=... .venv/bin/python docs/promo/run_videos.py [rec_process.py] [rec_promo.py]
"""

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / "build" / "promo" / "video"
DIST = ROOT / "dist" / "videos"
NAMES = {"rec_process.py": "脱敏与还原-使用流程.mp4", "rec_promo.py": "脱敏与还原-功能介绍.mp4"}

for script in sys.argv[1:] or list(NAMES):
    r = subprocess.run([sys.executable, "-X", "utf8", str(HERE / script)], cwd=HERE)
    print(script, "exit", r.returncode, flush=True)
    if r.returncode:
        sys.exit(r.returncode)
    DIST.mkdir(parents=True, exist_ok=True)
    shutil.copy2(OUT / NAMES[script], DIST / NAMES[script])
    print("->", DIST / NAMES[script])
