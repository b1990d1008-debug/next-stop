"""在项目终端查看私密建议：uv run --no-sync python scripts/read_suggestions.py --limit 20。"""

import argparse
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import storage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=20, help="最多读取 200 条")
    args = parser.parse_args()
    rows = storage.list_suggestions(args.limit)
    if not rows:
        print("还没有收到建议。")
    for row in rows:
        when = datetime.fromtimestamp(row["created"], ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M")
        print(f"[{when}] {row['category']}\n{row['body']}\n")


if __name__ == "__main__":
    main()
