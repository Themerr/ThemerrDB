"""Tests for the static title indexes."""

import json

import pytest

from src.search_index import build_indexes


def test_build_indexes(tmp_path):
    database = tmp_path / 'database'
    output = tmp_path / 'site' / 'assets' / 'search'
    movies = database / 'movies'
    movies.mkdir(parents=True)
    (movies / 'pages.json').write_text('{"pages":2}', encoding='utf-8')
    (movies / 'all_page_1.json').write_text('[{"id":1,"title":"Amélie","imdb_id":"tt1"}]', encoding='utf-8')
    (movies / 'all_page_2.json').write_text('[{"id":2,"title":"The Shawshank Redemption"}]', encoding='utf-8')
    (movies / 'all_page_3.json').write_text('[{"id":3,"title":"Removed"}]', encoding='utf-8')
    games = database / 'games'
    games.mkdir()
    (games / 'pages.json').write_text('{"pages":0}', encoding='utf-8')

    build_indexes(database, output)

    assert json.loads((output / 'movies.json').read_text(encoding='utf-8')) == [
        {'id': 1, 'title': 'Amélie'}, {'id': 2, 'title': 'The Shawshank Redemption'},
    ]
    assert json.loads((output / 'games.json').read_text(encoding='utf-8')) == []


def test_missing_page_fails_build(tmp_path):
    (tmp_path / 'games').mkdir()
    (tmp_path / 'games' / 'pages.json').write_text('{"pages":1}', encoding='utf-8')

    with pytest.raises(FileNotFoundError, match='all_page_1.json'):
        build_indexes(tmp_path, tmp_path / 'search')


@pytest.mark.parametrize('count', [-1, 1.5, True])
def test_invalid_page_count_fails_build(tmp_path, count):
    (tmp_path / 'games').mkdir()
    (tmp_path / 'games' / 'pages.json').write_text(json.dumps({'pages': count}), encoding='utf-8')

    with pytest.raises(ValueError, match='Invalid page count'):
        build_indexes(tmp_path, tmp_path / 'search')


def test_page_gap_is_not_filled_by_a_stale_page(tmp_path):
    category = tmp_path / 'movies'
    category.mkdir()
    (category / 'pages.json').write_text('{"pages":1}', encoding='utf-8')
    (category / 'all_page_2.json').write_text('[]', encoding='utf-8')

    with pytest.raises(FileNotFoundError, match='all_page_1.json'):
        build_indexes(tmp_path, tmp_path / 'search')
