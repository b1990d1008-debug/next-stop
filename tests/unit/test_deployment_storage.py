from pathlib import Path

from app import storage


def test_unconfigured_directory_keeps_local_path(monkeypatch):
    monkeypatch.delenv("NEXT_STOP_DATA_DIR", raising=False)
    assert storage.database_path() == storage.ROOT / "data" / "travel.db"
    monkeypatch.setenv("NEXT_STOP_DATA_DIR", "   ")
    assert storage.database_path() == storage.ROOT / "data" / "travel.db"


def test_persistent_directory_survives_new_connections(monkeypatch, tmp_path):
    directory = tmp_path / "mount" / "next-stop"
    monkeypatch.setenv("NEXT_STOP_DATA_DIR", str(directory))
    monkeypatch.setattr(storage, "DB_PATH", storage.database_path())
    assert storage.DB_PATH == directory / "travel.db"
    with storage._connect() as connection:
        connection.execute("INSERT INTO profiles VALUES (?, ?, ?)", ("cloud-test", '{"food":"不辣"}', 1))
    with storage._connect() as connection:
        saved = connection.execute("SELECT data FROM profiles WHERE user_id = ?", ("cloud-test",)).fetchone()
    assert saved == ('{"food":"不辣"}',)
    assert directory.is_dir()


def test_new_deployment_does_not_copy_local_data(monkeypatch, tmp_path):
    previous = tmp_path / "local"
    previous.mkdir()
    (previous / "travel.db").write_bytes(b"private local database")
    monkeypatch.setattr(storage, "ROOT", tmp_path)
    monkeypatch.setenv("NEXT_STOP_DATA_DIR", str(tmp_path / "cloud"))
    monkeypatch.setattr(storage, "DB_PATH", storage.database_path())
    with storage._connect() as connection:
        assert connection.execute("SELECT count(*) FROM profiles").fetchone() == (0,)
    assert (previous / "travel.db").read_bytes() == b"private local database"
