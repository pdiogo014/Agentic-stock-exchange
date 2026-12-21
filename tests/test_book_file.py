"""Real feed, step 1b: the order book recorded to disk, one gzip file per day.

Each line is one snapshot, as JSON with integers only:
{"t": time in ms when it arrived, "u": update id, "b": bids, "a": asks}
with each level as [price, quantity] in engine units, best first.

The file is folder/YYYY-MM-DD.jsonl.gz, the day in UTC of the snapshot's time. The
writer appends, so a restart on the same day carries on in the same file.
"""
import gzip
import json

from src.feed.binance import BookTop
from src.feed.book_file import BookWriter, book_line, day_of, parse_book_line, read_book_file

BOOK = BookTop(update_id=160, bids=[(9725040, 120000), (9725030, 80)], asks=[(9725050, 95000)])
EMPTY = BookTop(update_id=7, bids=[], asks=[])

DEC20 = 1_766_188_800_000  # 2025-12-20 00:00:00 UTC, in ms
DAY = 86_400_000


# One line


def test_book_line_is_compact_json_with_integers():
    line = book_line(1234, BOOK)
    assert json.loads(line) == {
        "t": 1234,
        "u": 160,
        "b": [[9725040, 120000], [9725030, 80]],
        "a": [[9725050, 95000]],
    }
    assert "\n" not in line


def test_line_goes_back_to_the_same_book():
    assert parse_book_line(book_line(1234, BOOK)) == (1234, BOOK)


def test_empty_sides_go_and_come_back():
    assert parse_book_line(book_line(5, EMPTY)) == (5, EMPTY)


def test_parsed_levels_are_tuples():
    _, book = parse_book_line(book_line(1, BOOK))
    assert all(isinstance(level, tuple) for level in book.bids + book.asks)


# Day in UTC


def test_day_of():
    assert day_of(DEC20) == "2025-12-20"
    assert day_of(DEC20 + DAY - 1) == "2025-12-20"
    assert day_of(DEC20 + DAY) == "2025-12-21"


# The writer


def test_writer_writes_one_line_per_book(tmp_path):
    writer = BookWriter(tmp_path)
    writer.write(DEC20 + 100, BOOK)
    writer.write(DEC20 + 200, EMPTY)
    writer.close()
    assert read_book_file(tmp_path / "2025-12-20.jsonl.gz") == [(DEC20 + 100, BOOK), (DEC20 + 200, EMPTY)]


def test_file_is_gzip_text_one_json_per_line(tmp_path):
    writer = BookWriter(tmp_path)
    writer.write(DEC20, BOOK)
    writer.close()
    with gzip.open(tmp_path / "2025-12-20.jsonl.gz", "rt") as f:
        lines = f.read().splitlines()
    assert lines == [book_line(DEC20, BOOK)]


def test_writer_starts_a_new_file_each_day(tmp_path):
    writer = BookWriter(tmp_path)
    writer.write(DEC20 + DAY - 100, BOOK)
    writer.write(DEC20 + DAY + 100, EMPTY)
    writer.close()
    assert read_book_file(tmp_path / "2025-12-20.jsonl.gz") == [(DEC20 + DAY - 100, BOOK)]
    assert read_book_file(tmp_path / "2025-12-21.jsonl.gz") == [(DEC20 + DAY + 100, EMPTY)]


def test_writer_appends_after_a_restart(tmp_path):
    first = BookWriter(tmp_path)
    first.write(DEC20 + 1, BOOK)
    first.close()
    second = BookWriter(tmp_path)
    second.write(DEC20 + 2, EMPTY)
    second.close()
    assert read_book_file(tmp_path / "2025-12-20.jsonl.gz") == [(DEC20 + 1, BOOK), (DEC20 + 2, EMPTY)]


def test_writer_makes_the_folder(tmp_path):
    folder = tmp_path / "book" / "btcusdt"
    writer = BookWriter(folder)
    writer.write(DEC20, BOOK)
    writer.close()
    assert (folder / "2025-12-20.jsonl.gz").exists()


def test_close_without_writing(tmp_path):
    BookWriter(tmp_path).close()
    assert list(tmp_path.iterdir()) == []


def test_writer_counts_lines(tmp_path):
    writer = BookWriter(tmp_path)
    for i in range(5):
        writer.write(DEC20 + i, BOOK)
    writer.close()
    assert writer.lines == 5


# Reading


def test_read_skips_a_cut_last_line(tmp_path):
    # the process can die in the middle of a line; the rest of the file is still good
    path = tmp_path / "2025-12-20.jsonl.gz"
    with gzip.open(path, "wt") as f:
        f.write(book_line(1, BOOK) + "\n")
        f.write('{"t": 2, "u": 1')
    assert read_book_file(path) == [(1, BOOK)]


def test_read_stops_at_a_cut_gzip_file(tmp_path):
    # if the process dies while writing, the gzip file itself can end too early
    whole = tmp_path / "whole.jsonl.gz"
    with gzip.open(whole, "wt") as f:
        for i in range(200):
            f.write(book_line(i, BOOK) + "\n")
    cut = tmp_path / "cut.jsonl.gz"
    cut.write_bytes(whole.read_bytes()[:-20])
    books = read_book_file(cut)
    assert 0 < len(books) <= 200
    assert books == [(i, BOOK) for i in range(len(books))]
