import os
import shutil

from db import connection
from demo.build_database import DEMO_DIR, SEED
from ui.main_window import main


if __name__ == "__main__":
    os.chdir(DEMO_DIR.parent)
    connection.DB_PATH = DEMO_DIR / "aura-demo.db"
    if not connection.DB_PATH.exists():
        shutil.copyfile(SEED, connection.DB_PATH)
    raise SystemExit(main())
