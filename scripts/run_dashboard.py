"""Launch the ProcLens AI FastAPI Server & Interactive Web Dashboard."""

from __future__ import annotations

import sys
from pathlib import Path

import uvicorn

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))


def main() -> None:
    print("=" * 72)
    print(" Starting ProcLens AI Web Dashboard & REST API")
    print(" Dashboard : http://127.0.0.1:8000")
    print(" Swagger   : http://127.0.0.1:8000/docs")
    print("=" * 72)
    uvicorn.run(
        "proclens.api.app:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )


if __name__ == "__main__":
    main()
