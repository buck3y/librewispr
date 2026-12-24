import multiprocessing
import sys

import sotto.packaged  # noqa: F401
from sotto.alone import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
