import gzip
import json

import pytest

from tabulint import (
    TabulintError, check_file, load_csv, load_dataset, load_json, load_jsonl,
)
from tabulint.cli import main


@pytest.mark.parametrize("suffix,reader,content", [
    (".CSV", load_csv, b'name,note\r\nAda,"two\r\nlines"\r\n'),
    (".Json", load_json, b'[{"name":"Ada"}]'),
    (".JsonL", load_jsonl, b'\n{"name":"Ada"}\n{"name":"Ben"}\n'),
    (".ndjson", load_jsonl, b'{"name":"Ada"}\n'),
])
def test_gzip_matches_plain_input(tmp_path, suffix, reader, content):
    plain = tmp_path / ("daily.export" + suffix)
    plain.write_bytes(content)
    compressed = tmp_path / (plain.name + ".Gz")
    compressed.write_bytes(gzip.compress(content))
    expected = load_dataset(plain)
    for load in (reader, load_dataset):
        result = load(compressed)
        assert type(result) is list
        assert result == expected
    assert check_file(compressed).path == str(compressed)


def test_gzip_csv_encoding_and_delimiter(tmp_path, capsys):
    path = tmp_path / "orders.csv.gz"
    path.write_bytes(gzip.compress("name;age\ncafé;21\n".encode("cp1252")))
    assert load_dataset(path, encoding="cp1252", delimiter=";") == [{"name": "café", "age": "21"}]
    assert main([str(path), "--delimiter", ";", "--encoding", "cp1252", "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["path"] == str(path)
    assert [p["name"] for p in report["profiles"]] == ["name", "age"]


@pytest.mark.parametrize("suffix,content", [
    ("csv", b"name,age\n"), ("csv", b" \t\n"), ("json", b"[]"), ("jsonl", b""),
])
def test_gzip_preserves_empty_source_metadata(tmp_path, capsys, suffix, content):
    plain = tmp_path / ("empty." + suffix)
    plain.write_bytes(content)
    path = tmp_path / (plain.name + ".gz")
    path.write_bytes(gzip.compress(content))
    report = check_file(path)
    assert report.field_names == check_file(plain).field_names
    assert report.issues == check_file(plain).issues
    assert main([str(path), "--allow-empty"]) == 0
    assert "empty-dataset" not in capsys.readouterr().out


@pytest.mark.parametrize("suffix,data,error", [
    ("csv", b"", "gzip"),
    ("csv", b"plain text", "gzip"),
    ("json", gzip.compress(b"[]")[:-4], "gzip"),
    ("jsonl", gzip.compress(b'{"a":1}')[:-8] + bytes(8), "gzip"),
    ("json", gzip.compress(b"\xff"), "decode"),
    ("csv", gzip.compress(b"a,a\n"), "duplicate column"),
    ("json", gzip.compress(b'[{"n":{"a":1,"a":2}}]'), "duplicate JSON key"),
    ("ndjson", gzip.compress(b'{"a":1}\n{'), "line 2"),
    ("txt", gzip.compress(b"hello"), "unsupported file type"),
])
def test_gzip_errors_retain_input_path(tmp_path, capsys, suffix, data, error):
    path = tmp_path / ("bad." + suffix + ".gz")
    path.write_bytes(data)
    with pytest.raises(TabulintError, match=error) as exc:
        load_dataset(path)
    assert str(path) in str(exc.value)
    assert main([str(path)]) == 2
    stderr = capsys.readouterr().err
    assert str(path) in stderr and error in stderr
    assert "Traceback" not in stderr


def test_gzip_requires_a_regular_file(tmp_path):
    path = tmp_path / "directory.json.gz"
    path.mkdir()
    with pytest.raises(TabulintError, match="not a regular file"):
        load_dataset(path)
