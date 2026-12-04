"""Repository-root launcher that works without an installation step."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "src"))

if "--benchmark" in sys.argv[1:]:
    sys.argv.remove("--benchmark")
    from yubi_voice_safety.benchmark import main
elif "--evaluate" in sys.argv[1:]:
    sys.argv.remove("--evaluate")
    from yubi_voice_safety.evaluation import main
else:
    from yubi_voice_safety.cli import main

raise SystemExit(main())
