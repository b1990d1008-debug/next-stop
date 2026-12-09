"""首页开场卡按访客轮换；验证真实 SQLite 分配，不连接服务或模型。"""

from concurrent.futures import ThreadPoolExecutor
import importlib.util

from app import storage


def fresh_storage():
    # 新模块有独立的锁和同步标记，可检查重载与多个服务实例共用同一库的情况。
    spec = importlib.util.spec_from_file_location("app._seed_rotation_check", storage.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.DB_PATH = storage.DB_PATH
    module.SEED_DIR = storage.SEED_DIR
    return module


def test_three_visitors_per_round_and_repeat_does_not_advance(guide_database):
    first = storage.assign_seed_postcard("visitor-first")
    assert first["code"] == "seed-1"
    assert storage.assign_seed_postcard("visitor-first")["code"] == first["code"]
    rest = [storage.assign_seed_postcard(f"visitor-{n}")["code"] for n in range(5)]
    assert rest == ["seed-2", "seed-3", "seed-1", "seed-2", "seed-3"]
    assert storage.assign_seed_postcard("visitor-first")["code"] == first["code"]
    assert storage.assign_seed_postcard("visitor-last")["code"] == "seed-1"
    assert all(card["claimed_by"] is None for card in storage.list_postcards(kinds=["seed"]))


def test_fresh_module_keeps_assignment_and_position(guide_database):
    assert storage.assign_seed_postcard("visitor-first")["code"] == "seed-1"
    assert storage.assign_seed_postcard("visitor-second")["code"] == "seed-2"
    restarted = fresh_storage()
    assert restarted.assign_seed_postcard("visitor-first")["code"] == "seed-1"
    assert restarted.assign_seed_postcard("visitor-third")["code"] == "seed-3"
    assert storage.assign_seed_postcard("visitor-fourth")["code"] == "seed-1"


def test_concurrent_independent_instances_rotate_without_duplicate_assignments(guide_database):
    storage.sync_seed_postcards()
    other = fresh_storage()
    other.sync_seed_postcards()
    modules = (storage, other)
    users = [f"parallel-{n}" for n in range(12)]
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit(modules[n % 2].assign_seed_postcard, user) for n, user in enumerate(users)]
        returned = {user: task.result()["code"] for user, task in zip(users, futures)}
    with storage._connect() as connection:
        rows = connection.execute("SELECT user_id, seed_code FROM postcard_seed_assignments ORDER BY id").fetchall()
    assert len(rows) == len(users)
    assert [code for _, code in rows] == ["seed-1", "seed-2", "seed-3"] * 4
    assert dict(rows) == returned


def test_concurrent_retries_for_one_visitor_consume_only_one_turn(guide_database):
    storage.sync_seed_postcards()
    other = fresh_storage()
    other.sync_seed_postcards()
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [pool.submit((storage, other)[n % 2].assign_seed_postcard, "same-visitor") for n in range(8)]
        assert {task.result()["code"] for task in futures} == {"seed-1"}
    assert storage.assign_seed_postcard("next-visitor")["code"] == "seed-2"


def test_hidden_assignment_is_replaced_and_other_visitors_keep_theirs(guide_database):
    assert storage.assign_seed_postcard("visitor-first")["code"] == "seed-1"
    assert storage.assign_seed_postcard("visitor-second")["code"] == "seed-2"
    assert storage.set_postcard_hidden("seed-1", True)
    assert storage.assign_seed_postcard("visitor-first")["code"] == "seed-3"
    assert storage.assign_seed_postcard("visitor-first")["code"] == "seed-3"
    assert storage.assign_seed_postcard("visitor-second")["code"] == "seed-2"
    assert storage.assign_seed_postcard("visitor-third")["code"] == "seed-2"
    assert storage.assign_seed_postcard("visitor-fourth")["code"] == "seed-3"


def test_hidden_last_card_does_not_restart_the_rotation(guide_database):
    assert storage.assign_seed_postcard("visitor-first")["code"] == "seed-1"
    assert storage.assign_seed_postcard("visitor-second")["code"] == "seed-2"
    storage.set_postcard_hidden("seed-2", True)
    assert storage.assign_seed_postcard("visitor-third")["code"] == "seed-3"
    assert storage.assign_seed_postcard("visitor-fourth")["code"] == "seed-1"


def test_only_visible_seed_or_no_seed(guide_database):
    storage.sync_seed_postcards()
    storage.set_postcard_hidden("seed-1", True)
    storage.set_postcard_hidden("seed-2", True)
    assert storage.assign_seed_postcard("visitor-first")["code"] == "seed-3"
    assert storage.assign_seed_postcard("visitor-second")["code"] == "seed-3"
    storage.set_postcard_hidden("seed-3", True)
    assert storage.assign_seed_postcard("visitor-first") is None
    assert storage.assign_seed_postcard("visitor-new") is None
    storage.set_postcard_hidden("seed-2", False)
    assert storage.assign_seed_postcard("visitor-new")["code"] == "seed-2"


def test_assignments_do_not_change_seed_content_or_wall_counts(guide_database):
    before_cards = storage.list_postcards(kinds=["seed"])
    before_stats = storage.wall_stats()
    for n in range(6):
        storage.assign_seed_postcard(f"visitor-{n}")
    assert storage.list_postcards(kinds=["seed"]) == before_cards
    assert storage.wall_stats() == before_stats
    assert storage.list_postcards() == []
