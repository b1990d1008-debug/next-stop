"""本地管理攻略和明信片，包含公开列表里看不到的隐藏和仅链接可见记录。"""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import storage


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="旅行管家本地管理")
    resources = parser.add_subparsers(dest="resource", required=True)
    guides = resources.add_parser("guides", help="管理攻略")
    commands = guides.add_subparsers(dest="action", required=True)
    commands.add_parser("list", help="列出全部攻略（含隐藏和仅链接可见）")
    for action in ("hide", "show"):
        command = commands.add_parser(action, help="隐藏攻略" if action == "hide" else "取消隐藏")
        command.add_argument("id")
    creator = commands.add_parser("creator", help="设置或取消达人标记")
    creator.add_argument("id")
    creator.add_argument("enabled", choices=("on", "off"))
    postcards = resources.add_parser("postcards", help="管理接力明信片")
    card_commands = postcards.add_subparsers(dest="action", required=True)
    card_commands.add_parser("list", help="列出全部明信片（含隐藏的和管家的开场明信片）")
    for action in ("hide", "show"):
        command = card_commands.add_parser(action, help="收回明信片" if action == "hide" else "取消收回")
        command.add_argument("code")
    args = parser.parse_args(argv)
    if args.resource == "postcards":
        return _postcards(args)
    if args.action == "list":
        fields = ("id", "kind", "visibility", "hidden", "uses", "title", "author_name")
        print("\t".join(fields))
        for guide in storage.list_all_guides():
            print("\t".join(str(guide[field]) for field in fields))
        return 0
    if not storage.get_guide(args.id):
        print("没有这份攻略", file=sys.stderr)
        return 1
    if args.action in ("hide", "show"):
        ok = storage.set_guide_flags(args.id, hidden=args.action == "hide")
    else:
        ok = storage.set_guide_flags(args.id, kind="creator" if args.enabled == "on" else "user")
    if not ok:
        print("没有这份攻略", file=sys.stderr)
        return 1
    print(f"已更新攻略：{args.id}")
    return 0


def _postcards(args) -> int:
    if args.action == "list":
        # 不打印寄件人和领取人的用户编号，只说有没有被领走
        fields = ("code", "kind", "depth", "hidden", "opened", "claimed", "from_name", "place", "note")
        print("\t".join(fields))
        for card in storage.list_postcards(kinds=["friend", "next", "seed"], limit=500, include_hidden=True):
            row = {**card, "claimed": int(bool(card["claimed_by"])), "place": card["place"].get("name", "")}
            print("\t".join(str(row[field]) for field in fields))
        return 0
    if not storage.get_postcard(args.code):
        print("没有这张明信片", file=sys.stderr)
        return 1
    storage.set_postcard_hidden(args.code, args.action == "hide")
    print(f"已{'收回' if args.action == 'hide' else '恢复'}明信片：{args.code}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
