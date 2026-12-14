"""`python -m app` 與打包後的 exe 進入點：開啟桌面視窗。"""

import sys

from app.desktop import main

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
