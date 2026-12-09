"""允许 ``python -m inventory_tracker`` 运行 CLI。"""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
