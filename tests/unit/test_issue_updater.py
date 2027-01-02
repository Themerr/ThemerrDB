"""
test_issue_updater.py

This module contains unit tests for the issue_updater module. The issue_updater module is responsible for
verifying and updating requests to update the ThemerrDB database. The tests in this module ensure that the
issue_updater module is functioning correctly by validating URLs and checking that the correct IDs are returned.
"""
# standard imports
from datetime import datetime as RealDateTime
import gzip
import json
import os
from queue import Queue
import threading
from unittest.mock import MagicMock, patch
from urllib.parse import urlparse

# lib imports
import pytest
import requests

# local imports
from src import updater


# reusables
@pytest.fixture(scope='module')
def youtube_url():
    return 'https://www.youtube.com/watch?v=qGPBFvDz_HM'


@pytest.fixture
def mock_igdb_api(monkeypatch):
    """Mock IGDB API responses for deterministic game and game-group tests."""
    game = {
        'id': 1638,
        'igdb_id': 1638,
        'name': 'GoldenEye 007',
        'release_dates': [{'y': 1997}],
        'cover': {'url': '//images.igdb.com/igdb/image/upload/t_thumb/co1.jpg'},
        'summary': 'A game summary.',
        'total_rating': 85,
        'involved_companies': [
            {'developer': True, 'company': {'country': 826}},
            {'developer': True, 'company': {'country': 826}},
            {'developer': True, 'company': {'country': 392}},
            {'developer': True, 'company': {'country': 999}},
            {'developer': True, 'company': 2},
            {'publisher': True, 'company': {'country': 840}},
            1,
        ],
        'url': 'https://www.igdb.com/games/goldeneye-007',
    }
    collection = {
        'id': 326,
        'name': 'James Bond',
        'slug': 'james-bond',
        'games': [game, {'total_rating': 75}, 1],
        'url': 'https://www.igdb.com/collections/james-bond',
    }
    franchise = {
        'id': 37,
        'name': 'James Bond',
        'slug': 'james-bond',
        'games': [game, {'total_rating': 100}, {'total_rating': 100}, {'total_rating': None}, {'total_rating': 101}],
        'url': 'https://www.igdb.com/franchises/james-bond',
    }
    response_by_endpoint = {
        'games': game,
        'collections': collection,
        'franchises': franchise,
    }

    def api_request(endpoint, query):
        if endpoint == 'games' and not ('goldeneye-007' in query or '(1638)' in query):
            return json.dumps([])
        if endpoint in {'collections', 'franchises'} and not (
                'james-bond' in query or '(326)' in query or '(37)' in query):
            return json.dumps([])

        return json.dumps([response_by_endpoint[endpoint]])

    monkeypatch.setattr(updater, 'wrapper', type('Wrapper', (), {'api_request': staticmethod(api_request)})())
    monkeypatch.setattr(updater.igdb_limiter, 'wait', lambda: None)


@pytest.fixture
def mock_tmdb_api(monkeypatch):
    """Mock TMDB API responses for deterministic movie, collection, and TV tests."""
    response_by_path = {
        'movie/710': {
            'id': 710,
            'imdb_id': 'tt0113189',
            'title': 'GoldenEye',
            'release_date': '1995-11-16',
            'poster_path': '/goldeneye.jpg',
            'overview': 'A movie summary.',
            'origin_country': ['gb', 'GB', 'US', None, 'invalid'],
            'production_countries': [{'iso_3166_1': 'JP'}],
            'vote_average': 6.5,
        },
        'movie/10378': {
            'id': 10378,
            'imdb_id': 'tt1254207',
            'title': 'Big Buck Bunny',
            'release_date': '2008-04-10',
            'poster_path': '/big-buck-bunny.jpg',
            'overview': 'A movie summary.',
        },
        'collection/645': {
            'id': 645,
            'name': 'James Bond Collection',
            'poster_path': '/james-bond.jpg',
            'overview': 'A collection summary.',
            'parts': [
                {'vote_average': 7.8, 'vote_count': 100},
                {'vote_average': 8.4, 'vote_count': 150},
                {'vote_average': 0, 'vote_count': 0},
            ],
        },
        'tv/1930': {
            'id': 1930,
            'name': 'The Beverly Hillbillies',
            'first_air_date': '1962-09-26',
            'poster_path': '/beverly-hillbillies.jpg',
            'overview': 'A TV summary.',
            'production_countries': [{'iso_3166_1': 'US'}],
            'vote_average': 0.2,
            'vote_count': 3,
        },
    }

    def requests_loop(url, **kwargs):
        request_path = urlparse(url).path.removeprefix('/3/')
        for path, payload in response_by_path.items():
            if request_path == path:
                response = MagicMock()
                response.status_code = 200
                response.json.return_value = payload
                return response

        raise AssertionError(f'Unexpected TMDB URL: {url}')

    monkeypatch.setenv('TMDB_API_KEY_V3', 'test-key')
    monkeypatch.setattr(updater, 'requests_loop', requests_loop)


@pytest.fixture
def mock_youtube_api(monkeypatch):
    """Mock YouTube validation for deterministic URL canonicalization tests."""
    monkeypatch.setenv('YOUTUBE_API_KEY', 'youtube-key')
    mock_youtube_build(
        monkeypatch=monkeypatch,
        response={
            'items': [
                {
                    'contentDetails': {
                        'duration': 'PT30S',
                    },
                    'status': {
                        'privacyStatus': 'public',
                    },
                },
            ],
        },
    )


def test_igdb_authorization(monkeypatch):
    """Tests if access token is returned from igdb_authorization method."""
    class Response:
        def json(self):
            return {'access_token': 'token'}

    def post(url, data):
        assert url == 'https://id.twitch.tv/oauth2/token'
        assert data['client_id'] == 'client-id'
        assert data['client_secret'] == 'client-secret'
        return Response()

    monkeypatch.setattr(updater.requests, 'post', post)

    auth = updater.igdb_authorization(
        client_id='client-id',
        client_secret='client-secret'
    )

    assert auth['access_token'] == 'token'


def test_get_igdb_wrapper_initializes_lazily(monkeypatch):
    """Test that the IGDB wrapper is created only when requested."""
    created = []

    class Wrapper:
        def __init__(self, client_id, auth_token):
            created.append((client_id, auth_token))

    monkeypatch.setenv('TWITCH_CLIENT_ID', 'client-id')
    monkeypatch.setenv('TWITCH_CLIENT_SECRET', 'client-secret')
    monkeypatch.setattr(updater, 'wrapper', None)
    monkeypatch.setattr(updater, 'igdb_authorization', lambda client_id, client_secret: {'access_token': 'token'})
    monkeypatch.setattr(updater, 'IGDBWrapper', Wrapper)

    wrapper = updater.get_igdb_wrapper()

    assert isinstance(wrapper, Wrapper)
    assert updater.get_igdb_wrapper() is wrapper
    assert created == [('client-id', 'token')]


@pytest.mark.parametrize('item_id, expected', [
    ('goldeneye-007', ('slug', '"goldeneye-007"')),
    ('1638', ('id', '1638')),
    (1638, ('id', 1638)),
])
def test_get_igdb_query_filter_identifies_slug_and_id(item_id, expected):
    """Test IGDB query filter selection for slugs and numeric ids."""
    assert updater._get_igdb_query_filter(item_id=item_id) == expected


def test_load_item_data_dispatches_by_provider(monkeypatch):
    """Test provider helper dispatch for game and non-game item types."""
    calls = []

    def load_igdb_item_data(item_type, item_id):
        calls.append(('igdb', item_type, item_id))
        return 'igdb-path', item_id, {'id': item_id}

    def load_tmdb_item_data(item_type, item_id):
        calls.append(('tmdb', item_type, item_id))
        return 'tmdb-path', item_id, {'id': item_id}

    monkeypatch.setattr(updater, '_load_igdb_item_data', load_igdb_item_data)
    monkeypatch.setattr(updater, '_load_tmdb_item_data', load_tmdb_item_data)

    assert updater._load_item_data(item_type='game_collection', item_id='james-bond') == (
        'igdb-path',
        'james-bond',
        {'id': 'james-bond'},
    )
    assert updater._load_item_data(item_type='movie', item_id='710') == (
        'tmdb-path',
        '710',
        {'id': '710'},
    )
    assert calls == [
        ('igdb', 'game_collection', 'james-bond'),
        ('tmdb', 'movie', '710'),
    ]


def test_create_tmdb_session_uses_session_params(monkeypatch):
    """Test the TMDB session keeps API credentials out of request URLs."""
    monkeypatch.setenv('TMDB_API_KEY_V3', 'tmdb-key')

    session = updater._create_tmdb_session()

    assert session.params == {'api_key': 'tmdb-key'}


def test_load_tmdb_item_data_builds_request_and_returns_payload(tmp_path, monkeypatch):
    """Test the TMDB helper builds the expected API request."""
    class Session:
        def get(self, **kwargs):
            return pytest.fail('mocked requests_loop should not call the request method')

    payload = {'id': 710, 'title': 'GoldenEye'}
    response = MagicMock()
    response.status_code = 200
    response.json.return_value = payload
    requests = []
    session = Session()

    def requests_loop(**kwargs):
        requests.append(kwargs)
        return response

    database_path = tmp_path / 'database' / 'movies' / 'themoviedb'
    monkeypatch.setitem(updater.databases['movie'], 'path', str(database_path))
    monkeypatch.setattr(updater, '_create_tmdb_session', lambda: session)
    monkeypatch.setattr(updater, 'requests_loop', requests_loop)

    result = updater._load_tmdb_item_data(item_type='movie', item_id='710')

    assert result == (str(database_path), '710', payload)
    assert requests[0]['url'] == 'https://api.themoviedb.org/3/movie/710'
    assert requests[0]['method'].__self__ is session
    assert requests[0]['method'].__func__ is Session.get
    assert requests[0]['no_retry_statuses'] == [404]


def test_load_existing_item_data_writes_duplicate_marker(tmp_path, monkeypatch):
    """Test existing item loading also writes duplicate metadata for issue updates."""
    item_file = tmp_path / '1638.json'
    item_file.write_text(json.dumps({'id': 1638}), encoding='utf-8')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(updater, 'args', type('Args', (), {'issue_update': True})())

    assert updater._load_existing_item_data(item_file=str(tmp_path / 'missing.json')) == {}
    assert updater._load_existing_item_data(item_file=str(item_file)) == {'id': 1638}
    assert (tmp_path / 'duplicate.md').read_text(encoding='utf-8') == 'This item already exists in the database.'


def test_build_issue_author_badge_links_to_approved_author_issues(monkeypatch):
    """Test contribution badge generation for an issue author."""
    encoded_query = (
        'repo%3AThemerr%2FThemerrDB%20is%3Aclosed%20'
        'label%3Aapprove-theme%20author%3Aoctocat'
    )

    monkeypatch.delenv('GITHUB_REPOSITORY', raising=False)
    badge = updater._build_issue_author_badge(
        badge_type='contributions',
        author='octocat',
    )

    assert badge == (
        '[![contributions](https://img.shields.io/github/issues-search?'
        f'query={encoded_query}&style=for-the-badge&label=contributions)]'
        f'(https://github.com/Themerr/ThemerrDB/issues?q={encoded_query})'
    )


def test_build_issue_author_badge_links_to_rejected_author_issues():
    """Test rejection badge generation for an issue author."""
    encoded_query = (
        'repo%3AThemerr%2FThemerrDB%20is%3Aclosed%20'
        'reason%3Anot-planned%20author%3Aoctocat'
    )

    badge = updater._build_issue_author_badge(
        badge_type='rejections',
        author='octocat',
        repository='Themerr/ThemerrDB',
    )

    assert badge == (
        '[![rejections](https://img.shields.io/github/issues-search?'
        f'query={encoded_query}&style=for-the-badge&label=rejections&color=red)]'
        f'(https://github.com/Themerr/ThemerrDB/issues?q={encoded_query})'
    )


def test_write_issue_comment_header_skips_without_author(tmp_path, monkeypatch):
    """Test issue comment header is omitted when the author login is unavailable."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('ISSUE_AUTHOR_LOGIN', raising=False)

    updater._write_issue_comment_header()

    assert not (tmp_path / 'comment.md').exists()


@pytest.mark.parametrize('item_type, json_data, expected', [
    (
        'game',
        {
            'name': 'GoldenEye 007',
            'release_dates': [{'y': 1997}],
            'cover': {'url': '//images.igdb.com/igdb/image/upload/t_thumb/co1.jpg'},
            'summary': 'Line 1\nLine 2',
        },
        {
            'issue_title': '[GAME]: GoldenEye 007 (1997)',
            'poster': '![poster](https://images.igdb.com/igdb/image/upload/t_cover_big/co1.jpg)',
            'summary': 'Line 1<br>Line 2',
            'title': 'GoldenEye 007',
            'year': 1997,
        },
    ),
    (
        'movie',
        {
            'title': 'GoldenEye',
            'release_date': '1995-11-16',
            'poster_path': '/goldeneye.jpg',
            'overview': 'A movie summary.',
        },
        {
            'issue_title': '[MOVIE]: GoldenEye (1995)',
            'poster': '![poster](https://image.tmdb.org/t/p/w185/goldeneye.jpg)',
            'summary': 'A movie summary.',
            'title': 'GoldenEye',
            'year': '1995',
        },
    ),
    (
        'movie_collection',
        {
            'name': 'James Bond Collection',
            'poster_path': '/james-bond.jpg',
            'overview': 'A collection summary.',
        },
        {
            'issue_title': '[MOVIE COLLECTION]: James Bond Collection',
            'poster': '![poster](https://image.tmdb.org/t/p/w185/james-bond.jpg)',
            'summary': 'A collection summary.',
            'title': 'James Bond Collection',
            'year': '',
        },
    ),
    (
        'tv_show',
        {
            'name': 'The Beverly Hillbillies',
            'first_air_date': '1962-09-26',
            'poster_path': '/beverly-hillbillies.jpg',
            'overview': 'A TV summary.',
        },
        {
            'issue_title': '[TV SHOW]: The Beverly Hillbillies (1962)',
            'poster': '![poster](https://image.tmdb.org/t/p/w185/beverly-hillbillies.jpg)',
            'summary': 'A TV summary.',
            'title': 'The Beverly Hillbillies',
            'year': '1962',
        },
    ),
])
def test_build_issue_metadata_for_item_types(item_type, json_data, expected):
    """Test issue metadata helper output for representative item types."""
    assert updater._build_issue_metadata(item_type=item_type, json_data=json_data) == expected


def test_write_issue_metadata_files(tmp_path, monkeypatch):
    """Test issue metadata file writing without running full item processing."""
    monkeypatch.chdir(tmp_path)

    updater._write_issue_metadata_files(
        item_type='game_collection',
        json_data={'id': 326, 'name': 'James Bond'},
        youtube_url='https://www.youtube.com/watch?v=themevideo',
    )

    assert (tmp_path / 'title.md').read_text(encoding='utf-8') == '[GAME COLLECTION]: James Bond'
    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert '| title | James Bond |' in comment
    assert '| id | 326 |' in comment
    assert '| youtube_theme_url | https://www.youtube.com/watch?v=themevideo |' in comment


def test_update_issue_audit_data_sets_original_submission_fields(tmp_path, monkeypatch, youtube_url):
    """Test audit metadata updates for a new issue submission."""
    class FixedDateTime(RealDateTime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 1, 1, tzinfo=tz)

    item_dir = tmp_path / 'database' / 'games' / 'igdb'
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('ISSUE_AUTHOR_USER_ID', 'user-1')
    monkeypatch.setitem(updater.databases['game'], 'path', str(item_dir))
    monkeypatch.setattr(updater, 'datetime', FixedDateTime)
    og_data = {'youtube_theme_url': youtube_url}

    updater._update_issue_audit_data(og_data=og_data, item_type='game', youtube_url=youtube_url)

    assert og_data['youtube_theme_added'] == og_data['youtube_theme_edited']
    assert og_data['youtube_theme_added_by'] == 'user-1'
    assert og_data['youtube_theme_edited_by'] == 'user-1'
    contributor_data = json.loads((tmp_path / 'database' / 'games' / 'contributors.json').read_text())
    assert contributor_data['user-1'] == {'items_added': 1, 'items_edited': 0}
    assert (tmp_path / 'auto_close.md').read_text() == updater.SAME_YOUTUBE_URL_CLOSE_MESSAGE


def test_update_issue_audit_data_closes_duplicate_without_replacement_request(tmp_path, monkeypatch, youtube_url):
    """Test duplicate submissions without replacement intent are auto-closed."""
    item_dir = tmp_path / 'database' / 'games' / 'igdb'
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('ISSUE_AUTHOR_USER_ID', 'user-1')
    monkeypatch.setitem(updater.databases['game'], 'path', str(item_dir))
    og_data = {
        'youtube_theme_added_by': 'existing-user',
        'youtube_theme_url': 'https://www.youtube.com/watch?v=oldvideoid0',
    }

    updater._update_issue_audit_data(
        og_data=og_data,
        item_type='game',
        youtube_url=youtube_url,
        issue_submission={},
    )

    assert (tmp_path / 'auto_close.md').read_text() == updater.DUPLICATE_NO_REPLACEMENT_REASON_CLOSE_MESSAGE


@pytest.mark.parametrize('issue_submission', [
    {'replacement_reason': 'Better quality version.', 'additional_information': []},
    {'replacement_reason': '', 'additional_information': updater.REPLACEMENT_REQUEST_OPTION},
])
def test_update_issue_audit_data_keeps_duplicate_open_with_replacement_request(
        tmp_path,
        monkeypatch,
        youtube_url,
        issue_submission):
    """Test duplicate replacement requests are left open for maintainer review."""
    item_dir = tmp_path / 'database' / 'games' / 'igdb'
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('ISSUE_AUTHOR_USER_ID', 'user-1')
    monkeypatch.setitem(updater.databases['game'], 'path', str(item_dir))
    og_data = {
        'youtube_theme_added_by': 'existing-user',
        'youtube_theme_url': 'https://www.youtube.com/watch?v=oldvideoid0',
    }

    updater._update_issue_audit_data(
        og_data=og_data,
        item_type='game',
        youtube_url=youtube_url,
        issue_submission=issue_submission,
    )

    assert not (tmp_path / 'auto_close.md').exists()


def test_write_item_files_writes_primary_and_imdb_copy(tmp_path, monkeypatch):
    """Test item file writing for movie primary and IMDb lookup files."""
    database_path = tmp_path / 'database' / 'movies' / 'themoviedb'
    imdb_dir = tmp_path / 'database' / 'movies' / 'imdb'
    item_data = {'id': 710, 'imdb_id': 'tt0113189', 'title': 'GoldenEye'}
    monkeypatch.setattr(updater, 'imdb_path', str(imdb_dir))

    updater._write_item_files(database_path=str(database_path), item_type='movie', og_data=item_data)

    assert json.loads((database_path / '710.json').read_text()) == item_data
    assert json.loads((imdb_dir / 'tt0113189.json').read_text()) == item_data


@pytest.mark.parametrize('unsafe_id', ['../710', '710/evil', '710.json'])
def test_write_item_files_rejects_unsafe_database_id(tmp_path, unsafe_id):
    """Test database item file writing rejects unsafe item identifiers."""
    database_path = tmp_path / 'database' / 'movies' / 'themoviedb'
    database_path_string = str(database_path)
    item_data = {'id': unsafe_id, 'title': 'GoldenEye'}

    with pytest.raises(ValueError, match='Invalid database item id'):
        updater._write_item_files(database_path=database_path_string, item_type='movie_collection', og_data=item_data)

    assert not database_path.exists()
    assert not (tmp_path / 'database' / 'movies' / '710.json').exists()


@pytest.mark.parametrize('unsafe_imdb_id', ['../tt0113189', 'tt0113189/evil', 'nm0113189'])
def test_write_item_files_rejects_unsafe_imdb_id(tmp_path, monkeypatch, unsafe_imdb_id):
    """Test movie file writing rejects unsafe IMDb identifiers before writing files."""
    database_path = tmp_path / 'database' / 'movies' / 'themoviedb'
    database_path_string = str(database_path)
    imdb_dir = tmp_path / 'database' / 'movies' / 'imdb'
    item_data = {'id': 710, 'imdb_id': unsafe_imdb_id, 'title': 'GoldenEye'}
    monkeypatch.setattr(updater, 'imdb_path', str(imdb_dir))

    with pytest.raises(ValueError, match='Invalid IMDb id'):
        updater._write_item_files(database_path=database_path_string, item_type='movie', og_data=item_data)

    assert not database_path.exists()
    assert not imdb_dir.exists()


def test_load_issue_submission_values_uses_supplied_values(monkeypatch):
    """Test fully supplied issue-update values bypass submission loading."""
    monkeypatch.setattr(
        updater,
        'process_submission',
        lambda: pytest.fail('submission file should not be read'),
    )
    assert updater._load_issue_submission_values(database_url='database-url', youtube_url='youtube-url') == (
        'database-url',
        'youtube-url',
        {},
    )


def test_load_issue_submission_values_reads_missing_values(monkeypatch):
    """Test missing issue-update values are loaded from submission data."""
    submission = {
        'database_url': '  https://www.igdb.com/games/goldeneye-007  ',
        'youtube_theme_url': 'raw-youtube-url',
    }
    monkeypatch.setattr(updater, 'process_submission', lambda: submission)
    assert updater._load_issue_submission_values(database_url=None, youtube_url=None) == (
        'https://www.igdb.com/games/goldeneye-007',
        'raw-youtube-url',
        submission,
    )


@pytest.mark.parametrize('database_url, item_type, item_id', [
    ('https://www.themoviedb.org/movie/710-goldeneye', 'movie', '710'),
    ('https://themoviedb.org/movie/710-goldeneye', 'movie', '710'),
    ('https://themoviedb.org/collection/645?language=en-US', 'movie_collection', '645'),
    ('https://themoviedb.org/tv/11285', 'tv_show', '11285'),
])
def test_match_database_url_accepts_tmdb_hostnames(database_url, item_type, item_id):
    """TMDB item links resolve with or without the www prefix."""
    assert updater._match_database_url(database_url) == (item_type, item_id)


@pytest.mark.parametrize('db_url, db_type, expected_labels', [
    ('https://www.igdb.com/games/goldeneye-007', 'game', ['type:GAME', 'country:GB', 'country:JP', 'rating:9']),
    ('https://www.igdb.com/collections/james-bond', 'game_collection',
     ['type:GAME COLLECTION', 'country:GB', 'country:JP', 'rating:8']),
    ('https://www.igdb.com/franchises/james-bond', 'game_franchise',
     ['type:GAME FRANCHISE', 'country:GB', 'country:JP', 'rating:10']),
    ('https://www.themoviedb.org/movie/710-goldeneye', 'movie', ['type:MOVIE', 'country:GB', 'country:US', 'rating:7']),
    ('https://www.themoviedb.org/movie/10378-big-buck-bunny', 'movie', ['type:MOVIE']),
    ('https://www.themoviedb.org/collection/645-james-bond-collection', 'movie_collection',
     ['type:MOVIE COLLECTION', 'rating:8']),
    ('https://www.themoviedb.org/tv/1930-the-beverly-hillbillies', 'tv_show',
     ['type:TV SHOW', 'country:US', 'rating:0']),
    ('https://themoviedb.org/tv/1930', 'tv_show', ['type:TV SHOW', 'country:US', 'rating:0']),
])
def test_process_issue_update(
        db_url,
        db_type,
        expected_labels,
        issue_update_args,
        mock_igdb_api,
        mock_tmdb_api,
        mock_youtube_api,
        youtube_url,
        tmp_path,
        monkeypatch,
):
    """Test submission routing and the workflow's generated metadata labels."""
    monkeypatch.chdir(tmp_path)

    data = updater.process_issue_update(database_url=db_url, youtube_url=youtube_url)

    assert data == db_type
    assert json.loads((tmp_path / 'issue-labels.json').read_text(encoding='utf-8')) == expected_labels
    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert f'| youtube_theme_url | {youtube_url} |' in comment
    assert '| Theme | Video | Available regions | Duration |' in comment
    assert f'| Submitted | [YouTube]({youtube_url}) | :green_circle: Worldwide | :green_circle: 0:30 (A) |' in comment
    assert '| Existing |' not in comment

    generated_theme_urls = []
    for item_file in (tmp_path / 'database').rglob('*.json'):
        item_data = json.loads(item_file.read_text(encoding='utf-8'))
        if db_type.startswith('game'):
            assert not item_data.keys() & {'games', 'involved_companies', 'total_rating'}
        if 'youtube_theme_url' in item_data:
            generated_theme_urls.append(item_data['youtube_theme_url'])

    assert generated_theme_urls
    assert set(generated_theme_urls) == {youtube_url}


@pytest.mark.parametrize('restrictions,expected_regions', [
    ({'blocked': ['US']}, ':x: Worldwide except US (US unavailable)'),
    ({'allowed': ['GB']}, ':x: Only in GB (US unavailable)'),
    ({'allowed': []}, ':x: None (blocked worldwide)'),
])
def test_process_issue_update_flags_us_region_failure(
        tmp_path, monkeypatch, issue_update_args, mock_tmdb_api, youtube_url, restrictions, expected_regions):
    """A submitted video unavailable in the US shows a red cross and an approval-blocking exception."""
    monkeypatch.chdir(tmp_path)
    submitted_video = {
        'contentDetails': {'duration': 'PT30S', 'regionRestriction': restrictions},
        'status': {'privacyStatus': 'public'},
    }

    with patch.object(updater, '_lookup_youtube_video', return_value=submitted_video):
        updater.process_issue_update(database_url='https://www.themoviedb.org/movie/710', youtube_url=youtube_url)

    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert f'| Submitted | [YouTube]({youtube_url}) | {expected_regions} |' in comment
    assert 'Video is not available in the USA.' in (tmp_path / 'exceptions.md').read_text(encoding='utf-8')


@pytest.mark.parametrize('existing_video,expected_overview,expected_duration,expected_us', [
    (None, ':x: None (video unavailable)', ':grey_question: Unknown', ':x:'),
    (RuntimeError('YouTube API unavailable'), ':grey_question: Unknown (YouTube lookup failed)',
     ':grey_question: Unknown', ':grey_question:'),
    ({
        'contentDetails': {'duration': 'PT10S', 'regionRestriction': {'blocked': ['US', 'DE']}},
        'status': {'privacyStatus': 'unlisted'},
    }, f':x: **{len(updater.ISO_REGION_CODES) - 2} regions** · {len(updater.ISO_REGION_CODES) - 3} only here',
        ':x: 0:10 (F)', ':x:'),
])
def test_process_replacement_compares_youtube_availability(
        tmp_path, monkeypatch, issue_update_args, mock_tmdb_api, youtube_url, existing_video,
        expected_overview, expected_duration, expected_us):
    """Report the previous video's regions and duration without blocking the replacement."""
    monkeypatch.chdir(tmp_path)
    previous_id = 'oldvideoid0'
    previous_url = f'https://www.youtube.com/watch?v={previous_id}'
    item_dir = tmp_path / updater.databases['movie']['path']
    item_dir.mkdir(parents=True)
    item_file = item_dir / '710.json'
    item_file.write_text(json.dumps({
        'id': 710,
        'youtube_theme_added_by': 'existing-user',
        'youtube_theme_url': previous_url,
        'youtube_theme_availability': {
            'video_id': previous_id, 'status': 'unavailable', 'reason': 'not_returned',
            'checked_on': '2026-01-01', 'changed_on': '2026-01-01',
        },
    }), encoding='utf-8')
    (tmp_path / 'submission.json').write_text(json.dumps({
        'database_url': 'https://www.themoviedb.org/movie/710',
        'youtube_theme_url': youtube_url,
        'replacement_reason': 'The current video is unavailable.',
    }), encoding='utf-8')
    submitted_video = {
        'contentDetails': {'duration': 'PT30S', 'regionRestriction': {'allowed': ['US', 'GB']}},
        'status': {'privacyStatus': 'public', 'embeddable': False},
    }

    with (
        patch.object(updater, '_lookup_youtube_video', side_effect=[submitted_video, existing_video]) as lookup,
        patch.object(updater, 'datetime') as clock,
    ):
        clock.now.return_value = RealDateTime(2026, 12, 14, tzinfo=updater.timezone.utc)
        assert updater.process_issue_update() == 'movie'

    assert [call.args[0] for call in lookup.call_args_list] == [youtube_url.split('=')[1], previous_id]
    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert f'| Video URL | [YouTube]({youtube_url}) | [YouTube]({previous_url}) |' in comment
    assert f'| Duration | :green_circle: 0:30 (A) | {expected_duration} |' in comment
    overview_row = next(row for row in comment.splitlines() if row.startswith('| Region overview |'))
    assert overview_row.startswith('| Region overview | :orange_circle: **2 regions**')
    assert overview_row.endswith(f' | {expected_overview} |')
    assert f'| United States (US) | :white_check_mark: | {expected_us} |' in comment
    assert (tmp_path / 'duplicate.md').exists()
    assert not (tmp_path / 'auto_close.md').exists()
    assert not (tmp_path / 'exceptions.md').exists()
    updated = json.loads(item_file.read_text(encoding='utf-8'))
    assert updated['youtube_theme_url'] == youtube_url
    assert updated['youtube_theme_availability'] == {
        'video_id': youtube_url.split('=')[1], 'status': 'available', 'privacy_status': 'public',
        'embeddable': False, 'age_restricted': False, 'region_restriction': {'allowed': ['GB', 'US']},
        'checked_on': '2026-12-14', 'changed_on': '2026-12-14',
    }
    imdb_file = tmp_path / updater.imdb_path / 'tt0113189.json'
    assert json.loads(imdb_file.read_text(encoding='utf-8')) == updated


@pytest.mark.parametrize('database_url,item_type,item_id,title,type_label', [
    ('https://www.themoviedb.org/movie/710', 'movie', 710, '[MOVIE]: GoldenEye (1995)', 'type:MOVIE'),
    ('https://www.igdb.com/games/goldeneye-007', 'game', 1638, '[GAME]: GoldenEye 007 (1997)', 'type:GAME'),
])
def test_process_replacement_with_unavailable_submission_keeps_existing_theme(
        tmp_path, monkeypatch, issue_update_args, mock_tmdb_api, mock_igdb_api, youtube_url,
        database_url, item_type, item_id, title, type_label):
    """An unavailable video still yields provider metadata and preserves the stored theme."""
    monkeypatch.chdir(tmp_path)
    previous_url = 'https://www.youtube.com/watch?v=oldvideoid0'
    item_dir = tmp_path / updater.databases[item_type]['path']
    item_dir.mkdir(parents=True)
    item_file = item_dir / f'{item_id}.json'
    existing_item = {
        'id': item_id,
        'youtube_theme_url': previous_url,
        'youtube_theme_availability': {
            'video_id': 'oldvideoid0', 'status': 'available', 'checked_on': '2026-12-13', 'changed_on': '2026-12-13',
        },
    }
    item_file.write_text(json.dumps(existing_item), encoding='utf-8')
    existing_video = {
        'contentDetails': {'duration': 'PT30S'},
        'status': {'privacyStatus': 'public'},
    }

    with patch.object(updater, '_lookup_youtube_video', side_effect=[None, existing_video]):
        assert updater.process_issue_update(database_url=database_url, youtube_url=youtube_url) is False

    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert f'| Video URL | [YouTube]({youtube_url}) | [YouTube]({previous_url}) |' in comment
    assert '| Region overview | :x: None (video unavailable) | :green_circle:' in comment
    assert '| United States (US) | :x: | :white_check_mark: |' in comment
    assert f'| id | {item_id} |' in comment
    assert (tmp_path / 'title.md').read_text(encoding='utf-8') == title
    assert type_label in json.loads((tmp_path / 'issue-labels.json').read_text(encoding='utf-8'))
    assert 'Video not found or unavailable' in (tmp_path / 'exceptions.md').read_text(encoding='utf-8')
    assert json.loads(item_file.read_text(encoding='utf-8')) == existing_item
    assert not (item_dir.parent / 'contributors.json').exists()
    assert not (tmp_path / 'auto_close.md').exists()


@pytest.mark.parametrize('existing_regions, submitted_regions, duration, stays_open', [
    pytest.param(None, {}, 'PT30S', True, id='missing-video'),
    pytest.param(RuntimeError('quota exceeded'), {}, 'PT30S', False, id='unknown-availability'),
    pytest.param({'blocked': ['US']}, {'allowed': ['US']}, 'PT30S', True, id='restores-us'),
    pytest.param({'blocked': ['DE']}, {}, 'PT30S', True, id='worldwide'),
    pytest.param({'allowed': ['US']}, {'blocked': ['DE']}, 'PT30S', True, id='moves-up-a-level'),
    pytest.param({'blocked': ['DE', 'FR']}, {'blocked': ['DE']}, 'PT30S', True, id='blocks-fewer-countries'),
    pytest.param({'allowed': ['US']}, {'allowed': ['GB', 'US']}, 'PT30S', True, id='adds-countries'),
    pytest.param({'allowed': ['GB', 'US']}, {'allowed': ['CA', 'US']}, 'PT30S', False, id='swaps-countries'),
    pytest.param({}, {'blocked': []}, 'PT30S', False, id='equal-availability'),
    pytest.param({}, {'allowed': ['US']}, 'PT30S', False, id='worse-availability'),
    pytest.param(None, {'blocked': ['US']}, 'PT30S', False, id='submitted-video-blocks-us'),
    pytest.param(None, {}, 'PT10S', False, id='submitted-video-too-short'),
])
def test_unchecked_replacement_requires_better_youtube_availability(
        tmp_path, monkeypatch, issue_update_args, mock_tmdb_api, youtube_url,
        existing_regions, submitted_regions, duration, stays_open):
    """Only a valid availability upgrade bypasses auto-close for an unchecked duplicate."""
    monkeypatch.chdir(tmp_path)
    existing_url = 'https://www.youtube.com/watch?v=oldvideoid0'
    item_dir = tmp_path / updater.databases['movie']['path']
    item_dir.mkdir(parents=True)
    (item_dir / '710.json').write_text(json.dumps({
        'id': 710,
        'youtube_theme_added_by': 'existing-user',
        'youtube_theme_url': existing_url,
    }), encoding='utf-8')
    (tmp_path / 'submission.json').write_text(json.dumps({
        'database_url': 'https://www.themoviedb.org/movie/710',
        'youtube_theme_url': youtube_url,
        'additional_information': [],
    }), encoding='utf-8')
    submitted_video = {
        'contentDetails': {'duration': duration, 'regionRestriction': submitted_regions},
        'status': {'privacyStatus': 'public'},
    }
    existing_video = existing_regions
    if isinstance(existing_regions, dict):
        existing_video = {
            'contentDetails': {'duration': 'PT30S', 'regionRestriction': existing_regions},
            'status': {'privacyStatus': 'public'},
        }

    with patch.object(updater, '_lookup_youtube_video', side_effect=[submitted_video, existing_video]) as lookup:
        assert updater.process_issue_update() == 'movie'

    assert lookup.call_count == 2
    assert (tmp_path / 'duplicate.md').exists()
    auto_close_file = tmp_path / 'auto_close.md'
    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert auto_close_file.exists() is not stays_open
    assert ('This replacement is open for review.' in comment) is stays_open
    if stays_open:
        assert not (tmp_path / 'exceptions.md').exists()
    else:
        assert auto_close_file.read_text(encoding='utf-8') == updater.DUPLICATE_NO_REPLACEMENT_REASON_CLOSE_MESSAGE


def test_youtube_comparison_keeps_us_visible_and_collapses_the_other_regions(tmp_path, monkeypatch, youtube_url):
    """List every non-US region once, with gains and losses first in the expander."""
    monkeypatch.chdir(tmp_path)
    status = {'privacyStatus': 'public'}
    allowed = ['US', 'AT', 'CH', 'DE', 'LU', 'CA', 'MX', 'AU', 'GB']
    submitted = updater.YouTubeReview(
        youtube_url,
        updater._describe_youtube_availability({
            'status': status,
            'contentDetails': {'regionRestriction': {'allowed': allowed}},
        }),
        found=True,
    )
    existing_url = 'https://www.youtube.com/watch?v=oldvideoid0'
    existing_video = {
        'status': status,
        'contentDetails': {'duration': 'PT30S', 'regionRestriction': {'blocked': ['AT', 'CH', 'DE', 'LU']}},
    }

    with patch.object(updater, '_lookup_youtube_video', return_value=existing_video):
        updater._write_youtube_review(submitted=submitted, existing_url=existing_url)

    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    visible, separator, details = comment.partition('<details>')
    existing_count = len(updater.ISO_REGION_CODES) - 4
    lost_count = existing_count - 5
    assert separator
    assert visible.strip().splitlines() == [
        '| | Submitted | Existing |',
        '| --- | --- | --- |',
        f'| Video URL | [YouTube]({youtube_url}) | [YouTube]({existing_url}) |',
        '| Duration | :grey_question: Unknown | :green_circle: 0:30 (A) |',
        '| Region overview | :orange_circle: **9 regions** · 4 only here | '
        f':yellow_circle: **{existing_count} regions** · {lost_count} only here |',
        '| United States (US) | :white_check_mark: | :white_check_mark: |',
    ]
    assert '<summary>Region details</summary>' in details
    detail_rows = [line for line in details.splitlines() if line.startswith('| ')]
    assert detail_rows[:6] == [
        '| Region | Submitted | Existing |',
        '| --- | --- | --- |',
        '| Austria (AT) | :white_check_mark: | :x: |',
        '| Germany (DE) | :white_check_mark: | :x: |',
        '| Luxembourg (LU) | :white_check_mark: | :x: |',
        '| Switzerland (CH) | :white_check_mark: | :x: |',
    ]
    assert detail_rows[6] == '| Afghanistan (AF) | :x: | :white_check_mark: |'
    assert '| Australia (AU) | :white_check_mark: | :white_check_mark: |' in detail_rows
    assert '| Åland Islands (AX) | :x: | :white_check_mark: |' in detail_rows
    assert '(US)' not in details
    assert len(detail_rows[2:]) == len(set(detail_rows[2:])) == len(updater.ISO_REGION_CODES) - 1
    assert details.strip().endswith('</details>')


def test_single_youtube_review_folds_a_long_allowlist(tmp_path, monkeypatch, youtube_url):
    monkeypatch.chdir(tmp_path)
    allowed = ['US', 'AT', 'CH', 'DE', 'LU', 'CA', 'MX', 'AU', 'GB']
    submitted = updater.YouTubeReview(
        youtube_url,
        updater._describe_youtube_availability({
            'status': {'privacyStatus': 'public'},
            'contentDetails': {'regionRestriction': {'allowed': allowed}},
        }),
        found=True,
    )

    assert updater._write_youtube_review(submitted=submitted) is None

    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    visible, separator, details = comment.partition('<details>')
    assert separator
    assert '| :orange_circle: Only in 9 regions |' in visible
    assert '- **Submitted allowed regions** AT, AU, CA, CH, DE, GB, LU, MX, US' in details


@pytest.mark.parametrize('item_type, metadata', [
    (
        'tv_show',
        {
            'genres': [{'id': 16, 'name': 'Animation'}],
            'original_language': 'ja',
        },
    ),
    (
        'tv_show',
        {
            'genres': [{'name': 'Animation'}],
            'languages': ['ja', None],
        },
    ),
    (
        'movie',
        {
            'genres': [{'id': 16, 'name': 'Animation'}],
            'origin_country': ['JP'],
        },
    ),
    (
        'tv_show',
        {
            'genres': [{'id': 16, 'name': 'Animation'}],
            'spoken_languages': [
                {'iso_639_1': 'zh'},
                {'iso_639_1': None},
                None,
            ],
        },
    ),
    (
        'movie',
        {
            'genres': [{'id': 16, 'name': 'Animation'}],
            'production_countries': [
                {'iso_3166_1': 'CN'},
                {'iso_3166_1': None},
                None,
            ],
        },
    ),
])
def test_is_anime_accepts_supported_tmdb_signals(item_type, metadata):
    """Anime detection accepts each language and country signal found in TMDB metadata."""
    assert updater._is_anime(item_type=item_type, json_data=metadata)


@pytest.mark.parametrize('item_type, metadata', [
    (
        'tv_show',
        {
            'genres': [{'id': 16, 'name': 'Animation'}],
            'original_language': 'en',
            'origin_country': ['US'],
        },
    ),
    (
        'tv_show',
        {
            'genres': [{'id': 18, 'name': 'Drama'}],
            'original_language': 'ja',
            'origin_country': ['JP'],
        },
    ),
    (
        'game',
        {
            'genres': [{'id': 16, 'name': 'Animation'}],
            'original_language': 'ja',
        },
    ),
    (
        'movie',
        {
            'genres': [None],
            'original_language': 'ja',
        },
    ),
])
def test_is_anime_rejects_items_without_both_signals(item_type, metadata):
    """Anime detection requires both animation and supported regional metadata."""
    assert not updater._is_anime(item_type=item_type, json_data=metadata)


def test_write_anime_marker(tmp_path, monkeypatch):
    """Anime requests write the marker consumed by the label workflow."""
    monkeypatch.chdir(tmp_path)

    updater._write_anime_marker(
        item_type='movie',
        json_data={
            'genres': [{'id': 16, 'name': 'Animation'}],
            'original_language': 'en',
        },
    )

    assert not (tmp_path / 'anime').exists()

    updater._write_anime_marker(
        item_type='movie',
        json_data={
            'genres': [{'id': 16, 'name': 'Animation'}],
            'original_language': 'ja',
        },
    )

    assert (tmp_path / 'anime').read_text(encoding='utf-8') == 'true\n'


def test_process_issue_update_invalid_youtube(issue_update_args, submission_invalid_youtube, mock_igdb_api):
    """Tests if the provided YouTube url is invalid and raises an exception."""
    data = updater.process_issue_update()
    assert not data
    assert data is False


@pytest.mark.parametrize('url_suffix', [
    '',
    '&list=PLE0hg-LdSfycrpTtMImPSqFLle4yYNzWD',
])
def test_check_youtube(youtube_url, url_suffix, mock_youtube_api):
    """Test that the review reports the canonical URL and availability."""
    review = updater.check_youtube(data={'youtube_theme_url': f'{youtube_url}{url_suffix}'})
    assert review == updater.YouTubeReview(
        youtube_url,
        updater.YouTubeAvailability('Worldwide', updater.YouTubeAvailabilityLevel.WORLDWIDE),
        found=True,
        duration=':green_circle: 0:30 (A)',
        availability_details={
            'video_id': youtube_url.split('=')[1], 'status': 'available', 'privacy_status': 'public',
            'embeddable': None, 'age_restricted': False, 'region_restriction': {},
        },
    )


@pytest.mark.parametrize('item_type, item_id', [
    ('game', 'goldeneye-007'),
    ('game', 1638),
    ('game_collection', 'james-bond'),
    ('game_collection', 326),
    ('game_franchise', 'james-bond'),
    ('game_franchise', 37),
    ('movie', 710),
    ('movie_collection', 645),
    ('tv_show', 1930),
])
def test_process_item_id(item_type, item_id, mock_igdb_api, mock_tmdb_api, youtube_url, tmp_path, monkeypatch):
    """Tests if the provided game_slug is valid and the created dictionary contains the required keys."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(updater, 'args', type('Args', (), {'issue_update': False})())

    data = updater.process_item_id(
        item_type=item_type,
        item_id=item_id,
        youtube_url=youtube_url
    )

    assert data['id']
    assert data['youtube_theme_url']


def test_main_daily_update(daily_update_args, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'gh-pages-template').mkdir()
    monkeypatch.setattr(updater, '_load_tmdb_export_ids', lambda **kwargs: {})
    monkeypatch.setattr(updater, '_write_open_request_outputs', lambda: None)

    updater.main()

    assert (tmp_path / 'database' / 'database_growth_stacked.svg').is_file()
    report = json.loads((tmp_path / 'database' / 'unavailable_themes.json').read_text(encoding='utf-8'))
    assert report == {'videos_checked': 0, 'videos_total': 0, 'items': []}


def test_main_daily_update_keeps_listed_movie_and_prunes_unlisted_collection(daily_update_args, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'gh-pages-template').mkdir()
    movie_dir = tmp_path / updater.databases['movie']['path']
    movie_dir.mkdir(parents=True)
    collection_dir = tmp_path / updater.databases['movie_collection']['path']
    collection_dir.mkdir(parents=True)
    (collection_dir.parent / 'pages.json').write_text('{"count": 1, "pages": 1}', encoding='utf-8')
    (collection_dir / '645.json').write_text('{"id": 645, "youtube_theme_added": 1700000000}', encoding='utf-8')
    movie = {'id': 68726, 'title': 'Pacific Rim', 'imdb_id': 'tt1663662', 'youtube_theme_added': 1700000000}
    movie_file = movie_dir / '68726.json'
    movie_file.write_text(json.dumps(movie), encoding='utf-8')
    monkeypatch.setenv('TMDB_API_KEY_V3', 'test-key')
    monkeypatch.setitem(updater.databases['movie'], 'all_items', [])
    lookup = MagicMock(return_value=MagicMock(status_code=404))
    monkeypatch.setattr(updater, 'requests_loop', lookup)
    monkeypatch.setattr(updater, '_load_tmdb_export_ids', lambda **kwargs: {
        'movie': {68726}, 'movie_collection': {123}, 'tv_show': {1930},
    })
    monkeypatch.setattr(updater, '_write_open_request_outputs', lambda: None)

    updater.main()

    lookup.assert_called_once()
    assert lookup.call_args.kwargs['url'].endswith('/movie/68726')
    assert json.loads(movie_file.read_text(encoding='utf-8')) == movie
    assert json.loads((movie_dir.parent / 'all_page_1.json').read_text(encoding='utf-8')) == [
        {'id': 68726, 'title': 'Pacific Rim', 'imdb_id': 'tt1663662'},
    ]
    assert not (collection_dir / '645.json').exists()
    assert json.loads((collection_dir.parent / 'pages.json').read_text(encoding='utf-8')) == {'count': 0, 'pages': 0}


def test_main_issue_update_movie(issue_update_args, submission_movie, mock_tmdb_api, mock_youtube_api):
    with patch.object(updater, 'datetime') as clock:
        clock.now.return_value = RealDateTime(2026, 12, 14, tzinfo=updater.timezone.utc)
        updater.main()
    file_path = os.path.join(os.getcwd(), 'database', 'movies', 'themoviedb', '10378.json')

    assert os.path.isfile(file_path)

    # ensure youtube_theme_url is correct
    with open(file_path, 'r') as f:
        data = json.load(f)

    assert data['youtube_theme_url'] == submission_movie['youtube_theme_url']
    assert data['youtube_theme_availability'] == {
        'video_id': submission_movie['youtube_theme_url'].split('=')[1],
        'status': 'available', 'privacy_status': 'public', 'embeddable': None,
        'age_restricted': False, 'region_restriction': {}, 'checked_on': '2026-12-14', 'changed_on': '2026-12-14',
    }


def test_main_issue_update_movie_collection(
        issue_update_args, submission_movie_collection, mock_tmdb_api, mock_youtube_api):
    updater.main()
    file_path = os.path.join(os.getcwd(), 'database', 'movie_collections', 'themoviedb', '645.json')

    assert os.path.isfile(file_path)

    # ensure youtube_theme_url is correct
    with open(file_path, 'r') as f:
        data = json.load(f)

    assert data['youtube_theme_url'] == submission_movie_collection['youtube_theme_url']


def test_main_issue_update_tv_show(issue_update_args, submission_tv_show, mock_tmdb_api, mock_youtube_api):
    updater.main()
    file_path = os.path.join(os.getcwd(), 'database', 'tv_shows', 'themoviedb', '1930.json')

    assert os.path.isfile(file_path)

    # ensure youtube_theme_url is correct
    with open(file_path, 'r') as f:
        data = json.load(f)

    assert data['youtube_theme_url'] == submission_tv_show['youtube_theme_url']


def test_main_issue_update_game(issue_update_args, submission_game, mock_igdb_api, mock_youtube_api):
    updater.main()
    file_path = os.path.join(os.getcwd(), 'database', 'games', 'igdb', '1638.json')

    assert os.path.isfile(file_path)

    # ensure youtube_theme_url is correct
    with open(file_path, 'r') as f:
        data = json.load(f)

    assert data['youtube_theme_url'] == submission_game['youtube_theme_url']


def test_main_issue_update_game_collection(
        issue_update_args, submission_game_collection, mock_igdb_api, mock_youtube_api):
    updater.main()
    file_path = os.path.join(os.getcwd(), 'database', 'game_collections', 'igdb', '326.json')

    assert os.path.isfile(file_path)

    # ensure youtube_theme_url is correct
    with open(file_path, 'r') as f:
        data = json.load(f)

    assert data['youtube_theme_url'] == submission_game_collection['youtube_theme_url']


def test_main_issue_update_game_franchise(
        issue_update_args, submission_game_franchise, mock_igdb_api, mock_youtube_api):
    updater.main()
    file_path = os.path.join(os.getcwd(), 'database', 'game_franchises', 'igdb', '37.json')

    assert os.path.isfile(file_path)

    # ensure youtube_theme_url is correct
    with open(file_path, 'r') as f:
        data = json.load(f)

    assert data['youtube_theme_url'] == submission_game_franchise['youtube_theme_url']


def test_process_submission(submission_movie):
    """Tests if the submission file is processed correctly."""
    data = updater.process_submission()

    assert data['database_url'] == submission_movie['database_url']
    assert data['youtube_theme_url'] == submission_movie['youtube_theme_url']


def test_process_submission_invalid_key(submission_invalid_key, exceptions_file):
    """Tests if the submission file is processed correctly."""
    with pytest.raises(Exception, match=r'Error processing issue body, please edit and correct the issue body\.'):
        updater.process_submission()

    assert os.path.isfile(exceptions_file)

    with open(exceptions_file, 'r') as f:
        contents = f.read()

    assert contents


def test_process_submission_empty_value(submission_empty_value, exceptions_file):
    """Tests if the submission file is processed correctly."""
    with pytest.raises(Exception, match=r'Error processing issue body, please edit and correct the issue body\.'):
        updater.process_submission()

    assert os.path.isfile(exceptions_file)

    with open(exceptions_file, 'r') as f:
        contents = f.read()

    assert contents


@pytest.mark.parametrize('github_actions_env, expected_prefix', [
    ('true', '::warning::'),
    (None, 'WARNING: '),
])
def test_print_github_warning(github_actions_env, expected_prefix, monkeypatch, capsys):
    """Test that print_github_warning emits the correct format depending on environment."""
    if github_actions_env:
        monkeypatch.setenv('GITHUB_ACTIONS', github_actions_env)
    else:
        monkeypatch.delenv('GITHUB_ACTIONS', raising=False)

    updater.print_github_warning('test warning message')

    captured = capsys.readouterr()
    assert captured.out.strip() == f'{expected_prefix}test warning message'


@pytest.mark.parametrize('github_actions_env, expected_prefix', [
    ('true', '::error::'),
    (None, 'ERROR: '),
])
def test_print_github_error(github_actions_env, expected_prefix, monkeypatch, capsys):
    """Test that print_github_error emits the correct format depending on environment."""
    if github_actions_env:
        monkeypatch.setenv('GITHUB_ACTIONS', github_actions_env)
    else:
        monkeypatch.delenv('GITHUB_ACTIONS', raising=False)

    updater.print_github_error('test error message')

    captured = capsys.readouterr()
    assert captured.out.strip() == f'{expected_prefix}test error message'


@pytest.mark.parametrize('item_type', ['movie', 'movie_collection', 'tv_show'])
@pytest.mark.parametrize('status', [404, 500, None])
def test_process_item_id_daily_refresh_uses_stored_tmdb_data(
        item_type, status, tmp_path, monkeypatch, daily_update_args):
    """Keep stored TMDB metadata when the API cannot refresh it."""
    item_id = '42903'

    tmp_db_path = tmp_path / 'database' / item_type / 'themoviedb'
    tmp_db_path.mkdir(parents=True)
    stale_file = tmp_db_path / f'{item_id}.json'
    stored_data = {'id': int(item_id), 'title': 'Stored Item'}
    stale_file.write_text(json.dumps(stored_data), encoding='utf-8')

    monkeypatch.setitem(updater.databases[item_type], 'path', str(tmp_db_path))
    monkeypatch.setenv('TMDB_API_KEY_V3', 'test_key')

    mock_response = MagicMock(status_code=status) if status is not None else None

    with patch('src.updater.requests_loop', return_value=mock_response):
        data = updater.process_item_id(item_type=item_type, item_id=item_id)

    assert data == stored_data
    assert json.loads(stale_file.read_text(encoding='utf-8')) == stored_data


@pytest.mark.parametrize('item_type', ['movie', 'movie_collection', 'tv_show'])
def test_process_item_id_tmdb_not_found_no_stale_file(item_type, tmp_path, monkeypatch, daily_update_args):
    """A failed TMDB lookup without stored metadata returns no item."""
    item_id = '42903'

    tmp_db_path = tmp_path / 'database' / item_type / 'themoviedb'
    tmp_db_path.mkdir(parents=True)

    monkeypatch.setitem(updater.databases[item_type], 'path', str(tmp_db_path))
    monkeypatch.setenv('TMDB_API_KEY_V3', 'test_key')

    mock_response = MagicMock()
    mock_response.status_code = 404

    with patch('src.updater.requests_loop', return_value=mock_response):
        data = updater.process_item_id(item_type=item_type, item_id=item_id)

    assert data == {}


@pytest.mark.parametrize('failure', [None, 'download', 'http', 'empty', 'truncated', 'bad_id', 'invalid_json'])
def test_prune_tmdb_items_requires_complete_exports(tmp_path, monkeypatch, failure):
    """Remove unlisted records only after all five exports have been validated."""
    monkeypatch.chdir(tmp_path)

    class ExportDateTime(RealDateTime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 1, 12, tzinfo=tz)

    monkeypatch.setattr(updater, 'datetime', ExportDateTime)
    export_start = int(RealDateTime(2026, 12, 1, tzinfo=updater.timezone.utc).timestamp())

    records = [
        ('movie', {'id': 10, 'imdb_id': 'tt10'}),
        ('movie', {'id': 11, 'imdb_id': 'tt11'}),
        ('movie', {'id': 12, 'imdb_id': None}),
        ('movie', {'id': 13, 'youtube_theme_added': export_start}),
        ('movie', {'id': 20}),
        ('movie_collection', {'id': 30}),
        ('tv_show', {'id': 40}),
        ('tv_show', {'id': 41}),
        ('game', {'id': 50}),
    ]
    files = {}
    for item_type, record in records:
        item_dir = tmp_path / updater.databases[item_type]['path']
        item_dir.mkdir(parents=True, exist_ok=True)
        item_file = item_dir / f'{record["id"]}.json'
        item_file.write_text(json.dumps(record), encoding='utf-8')
        files[record['id']] = item_file
    (files[10].parent / 'other.json').mkdir()
    (files[10].parent / 'notes.json').write_text('{}', encoding='utf-8')

    imdb_dir = tmp_path / updater.imdb_path
    imdb_dir.mkdir(parents=True)
    matching_imdb_file = imdb_dir / 'tt10.json'
    matching_imdb_file.write_text('{"id": 10}', encoding='utf-8')
    reassigned_imdb_file = imdb_dir / 'tt11.json'
    reassigned_imdb_file.write_text('{"id": 20}', encoding='utf-8')

    exported_ids = {
        'movie_ids': 1,
        'adult_movie_ids': 20,
        'collection_ids': 2,
        'tv_series_ids': 3,
        'adult_tv_series_ids': 40,
    }
    requested_exports = []

    def download(url, timeout):
        assert timeout == 30
        filename = urlparse(url).path.rsplit('/', 1)[-1]
        assert filename.endswith('_12_01_2026.json.gz')
        export_name = filename.removesuffix('_12_01_2026.json.gz')
        requested_exports.append(export_name)
        payload = gzip.compress(json.dumps({'id': exported_ids[export_name]}).encode() + b'\n')
        if export_name == 'adult_tv_series_ids':
            if failure == 'download':
                raise requests.ConnectionError('export unavailable')
            if failure == 'http':
                response = requests.Response()
                response.status_code = 404
                response.url = url
                return response
            payload = {
                'empty': gzip.compress(b''),
                'truncated': payload[:-4],
                'bad_id': gzip.compress(b'{"id": false}\n'),
                'invalid_json': gzip.compress(b'{\n'),
            }.get(failure, payload)
        return MagicMock(content=payload)

    monkeypatch.setattr(updater.requests, 'get', download)

    updater._prune_tmdb_items()

    assert requested_exports == list(exported_ids)
    removed_ids = {10, 11, 12, 30, 41} if failure is None else set()
    assert {item_id for item_id, item_file in files.items() if not item_file.exists()} == removed_ids
    assert matching_imdb_file.exists() is (failure is not None)
    assert reassigned_imdb_file.read_text(encoding='utf-8') == '{"id": 20}'
    assert (files[10].parent / 'notes.json').is_file()


def test_queue_handler_skips_empty_data():
    """Test that queue_handler does not crash or append anything when process_item_id returns empty dict."""
    original_items = list(updater.databases['movie']['all_items'])

    with patch('src.updater.process_item_id', return_value={}):
        updater.queue_handler(item=('movie', '42903'))

    assert updater.databases['movie']['all_items'] == original_items


@pytest.mark.parametrize('item_type, item_id, response, expected', [
    (
        'movie',
        '710',
        {
            'id': 710,
            'imdb_id': 'tt0113189',
            'title': 'GoldenEye',
        },
        {
            'id': 710,
            'imdb_id': 'tt0113189',
            'title': 'GoldenEye',
        },
    ),
    (
        'game',
        '1638',
        {
            'id': 1638,
            'name': 'GoldenEye 007',
        },
        {
            'id': 1638,
            'title': 'GoldenEye 007',
        },
    ),
])
def test_queue_handler_appends_processed_item(item_type, item_id, response, expected, monkeypatch):
    """Test that queue_handler appends processed movie and non-movie records."""
    monkeypatch.setitem(updater.databases[item_type], 'all_items', [])

    with patch('src.updater.process_item_id', return_value=response) as process_item_id:
        updater.queue_handler(item=(item_type, item_id))

    process_item_id.assert_called_once_with(item_type=item_type, item_id=item_id)
    assert updater.databases[item_type]['all_items'] == [expected]


def test_process_queue_task_done_called_on_exception(monkeypatch):
    """Test that queue.task_done() is always called even when queue_handler raises an exception."""
    test_queue = Queue()
    test_queue.put(('movie', '99999'))

    task_done_called = threading.Event()
    original_task_done = test_queue.task_done

    def patched_task_done():
        original_task_done()
        task_done_called.set()

    monkeypatch.setattr(test_queue, 'task_done', patched_task_done)
    monkeypatch.setattr(updater, 'queue', test_queue)

    with patch('src.updater.queue_handler', side_effect=RuntimeError('simulated failure')):
        thread = threading.Thread(target=updater.process_queue, daemon=True)
        thread.start()
        assert task_done_called.wait(timeout=5), 'queue.task_done() was not called within timeout'
        test_queue.join()


def test_requests_loop_no_retry_on_permanent_status():
    """Test that requests_loop does not retry when the status code is in no_retry_statuses."""
    mock_response = MagicMock()
    mock_response.status_code = 404

    call_count = 0

    def mock_method(url, headers):
        nonlocal call_count
        call_count += 1
        return mock_response

    result = updater.requests_loop(
        url='https://api.themoviedb.org/3/movie/42903',
        method=mock_method,
        max_tries=3,
        no_retry_statuses=[404],
    )

    assert result.status_code == 404
    assert call_count == 1


def test_requests_loop_returns_allowed_status():
    """Test that requests_loop returns immediately for allowed statuses."""
    mock_response = MagicMock()
    mock_response.status_code = 200

    def mock_method(url, headers):
        return mock_response

    result = updater.requests_loop(
        url='https://api.themoviedb.org/3/movie/1',
        method=mock_method,
    )

    assert result == mock_response


def test_requests_loop_retries_on_non_permanent_error():
    """Test that requests_loop retries the expected number of times for non-permanent errors."""
    mock_response = MagicMock()
    mock_response.status_code = 500

    call_count = 0

    def mock_method(url, headers):
        nonlocal call_count
        call_count += 1
        return mock_response

    result = updater.requests_loop(
        url='https://api.themoviedb.org/3/movie/42903',
        method=mock_method,
        max_tries=3,
        no_retry_statuses=[404],
    )

    assert result.status_code == 500
    assert call_count == 3


def test_requests_loop_logs_request_exception(monkeypatch, capsys):
    """Test that requests_loop handles request exceptions and returns the last response."""
    monkeypatch.setattr(updater.tmdb_limiter, 'wait', lambda: None)
    monkeypatch.setattr(updater.time, 'sleep', lambda seconds: None)

    def mock_method(url, headers):
        raise updater.requests.exceptions.RequestException('network unavailable')

    result = updater.requests_loop(
        url='https://api.themoviedb.org/3/movie/1',
        method=mock_method,
        max_tries=1,
    )

    captured = capsys.readouterr()
    assert result is None
    assert 'network unavailable' in captured.out


def test_start_queue_workers_stops_on_runtime_error(monkeypatch, capsys):
    """Test that worker startup stops cleanly when a thread cannot be started."""
    class FailingThread:
        daemon = False

        def __init__(self, target):
            assert target == updater.process_queue

        def start(self):
            raise RuntimeError('thread failed')

    monkeypatch.setattr(updater.threading, 'Thread', FailingThread)

    updater.start_queue_workers(worker_count=2)

    captured = capsys.readouterr()
    assert 'RuntimeError encountered: thread failed' in captured.out


def test_process_item_id_igdb_missing_result_raises(tmp_path, monkeypatch):
    """Test that IGDB lookup failures are reported through exception_writer."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setitem(updater.databases['game'], 'path', str(tmp_path / 'database' / 'games' / 'igdb'))
    monkeypatch.setattr(updater.igdb_limiter, 'wait', lambda: None)
    monkeypatch.setattr(updater, 'wrapper', type('Wrapper', (), {
        'api_request': lambda self, endpoint, query: json.dumps([]),
    })())
    monkeypatch.setattr(updater, 'args', type('Args', (), {'issue_update': False})())

    with pytest.raises(Exception, match='Error getting game id'):
        updater.process_item_id(item_type='game', item_id='missing')


def test_process_item_id_tmdb_non_200_raises(tmp_path, monkeypatch):
    """Test that unexpected TMDB statuses fail through exception_writer."""
    errors = []
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('TMDB_API_KEY_V3', 'test-key')
    monkeypatch.setitem(updater.databases['movie'], 'path', str(tmp_path / 'database' / 'movies' / 'themoviedb'))
    monkeypatch.setattr(updater, 'args', type('Args', (), {'issue_update': False})())

    mock_response = MagicMock()
    mock_response.status_code = 500
    monkeypatch.setattr(updater, 'requests_loop', lambda **kwargs: mock_response)

    def exception_writer(error, name, end_program=False):
        errors.append((str(error), name, end_program))

    monkeypatch.setattr(updater, 'exception_writer', exception_writer)

    data = updater.process_item_id(item_type='movie', item_id='1')

    assert data == {}
    assert errors == [('tmdb api returned a non 200 status code of: 500', 'tmdb', True)]


def test_process_item_id_missing_id_raises(tmp_path, monkeypatch):
    """Test that missing API ids are rejected before writing database files."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('TMDB_API_KEY_V3', 'test-key')
    monkeypatch.setitem(updater.databases['movie'], 'path', str(tmp_path / 'database' / 'movies' / 'themoviedb'))
    monkeypatch.setattr(updater, 'args', type('Args', (), {'issue_update': False})())

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {'title': 'Missing ID'}
    monkeypatch.setattr(updater, 'requests_loop', lambda **kwargs: mock_response)

    with pytest.raises(Exception, match='Error processing game'):
        updater.process_item_id(item_type='movie', item_id='1')


def test_process_item_id_without_args_writes_movie_and_logs_missing_imdb(tmp_path, monkeypatch, capsys):
    """Test the non-issue-update path when args has not been initialized."""
    movie_dir = tmp_path / 'database' / 'movies' / 'themoviedb'
    imdb_dir = tmp_path / 'database' / 'movies' / 'imdb'
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('TMDB_API_KEY_V3', 'test-key')
    monkeypatch.setitem(updater.databases['movie'], 'path', str(movie_dir))
    monkeypatch.setattr(updater, 'imdb_path', str(imdb_dir))
    monkeypatch.delattr(updater, 'args', raising=False)

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        'id': 1,
        'title': 'No IMDb',
        'release_date': '2026-01-01',
        'poster_path': '/poster.jpg',
        'overview': 'Overview',
    }
    monkeypatch.setattr(updater, 'requests_loop', lambda **kwargs: mock_response)

    data = updater.process_item_id(item_type='movie', item_id='1')

    captured = capsys.readouterr()
    assert data['id'] == 1
    assert (movie_dir / '1.json').is_file()
    assert "Error getting imdb_id" in captured.out


@pytest.mark.parametrize('item_type,item_id,expected_endpoint,response,expected_title', [
    (
        'game',
        'goldeneye-007',
        'games',
        {
            'id': 1638,
            'igdb_id': 1638,
            'name': 'GoldenEye 007',
            'release_dates': [{'y': 1997}],
            'cover': {'url': '//images.igdb.com/igdb/image/upload/t_thumb/co1.jpg'},
            'summary': 'Line 1\nLine 2',
            'url': 'https://www.igdb.com/games/goldeneye-007',
        },
        '[GAME]: GoldenEye 007 (1997)',
    ),
    (
        'game_collection',
        'james-bond',
        'collections',
        {
            'id': 326,
            'name': 'James Bond',
            'slug': 'james-bond',
            'url': 'https://www.igdb.com/collections/james-bond',
        },
        '[GAME COLLECTION]: James Bond',
    ),
    (
        'game_franchise',
        'james-bond',
        'franchises',
        {
            'id': 37,
            'name': 'James Bond',
            'slug': 'james-bond',
            'url': 'https://www.igdb.com/franchises/james-bond',
        },
        '[GAME FRANCHISE]: James Bond',
    ),
])
def test_process_item_id_igdb_issue_update_writes_metadata(
        item_type,
        item_id,
        expected_endpoint,
        response,
        expected_title,
        tmp_path,
        monkeypatch,
        youtube_url,
):
    """Test issue-update metadata for IGDB item types."""
    item_dir = tmp_path / 'database' / f'{item_type}s' / 'igdb'
    if item_type == 'game':
        item_dir = tmp_path / 'database' / 'games' / 'igdb'
    elif item_type == 'game_collection':
        item_dir = tmp_path / 'database' / 'game_collections' / 'igdb'
    elif item_type == 'game_franchise':
        item_dir = tmp_path / 'database' / 'game_franchises' / 'igdb'

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('ISSUE_AUTHOR_USER_ID', '1234')
    monkeypatch.setitem(updater.databases[item_type], 'path', str(item_dir))
    monkeypatch.setattr(updater.igdb_limiter, 'wait', lambda: None)
    monkeypatch.setattr(updater, 'args', type('Args', (), {'issue_update': True})())

    def api_request(endpoint, query):
        assert endpoint == expected_endpoint
        assert item_id in query
        prefix = '' if item_type == 'game' else 'games.'
        assert f'{prefix}involved_companies.company.country' in query
        assert f'{prefix}involved_companies.developer' in query
        assert f'{prefix}total_rating' in query
        return json.dumps([response])

    monkeypatch.setattr(updater, 'wrapper', type('Wrapper', (), {'api_request': staticmethod(api_request)})())

    data = updater.process_item_id(item_type=item_type, item_id=item_id, youtube_url=youtube_url)

    assert data['youtube_theme_added_by'] == '1234'
    assert data['youtube_theme_edited_by'] == '1234'
    assert data['youtube_theme_url'] == youtube_url
    assert (tmp_path / 'title.md').read_text() == expected_title
    assert (item_dir / f'{response["id"]}.json').is_file()


def test_process_item_id_issue_update_marks_existing_duplicate_and_auto_close(tmp_path, monkeypatch, youtube_url):
    """Test existing issue updates write duplicate and auto-close metadata in an isolated database."""
    item_dir = tmp_path / 'database' / 'games' / 'igdb'
    item_dir.mkdir(parents=True)
    item_file = item_dir / '1638.json'
    item_file.write_text(json.dumps({
        'id': 1638,
        'youtube_theme_added_by': 'existing-user',
        'youtube_theme_url': youtube_url,
    }))
    contributor_file = tmp_path / 'database' / 'games' / 'contributors.json'
    contributor_file.write_text(json.dumps({
        '1234': {
            'items_added': 0,
            'items_edited': 0,
        },
    }))

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('ISSUE_AUTHOR_USER_ID', '1234')
    monkeypatch.setitem(updater.databases['game'], 'path', str(item_dir))
    monkeypatch.setattr(updater.igdb_limiter, 'wait', lambda: None)
    monkeypatch.setattr(updater, 'args', type('Args', (), {'issue_update': True})())

    def api_request(endpoint, query):
        assert endpoint == 'games'
        assert '1638' in query
        return json.dumps([{
            'id': 1638,
            'name': 'GoldenEye 007',
            'release_dates': [{'y': 1997}],
            'cover': {'url': '//images.igdb.com/igdb/image/upload/t_thumb/co1.jpg'},
            'summary': 'Line 1',
            'url': 'https://www.igdb.com/games/goldeneye-007',
        }])

    monkeypatch.setattr(updater, 'wrapper', type('Wrapper', (), {'api_request': staticmethod(api_request)})())

    data = updater.process_item_id(item_type='game', item_id=1638, youtube_url=youtube_url)

    contributor_data = json.loads(contributor_file.read_text())
    assert data['youtube_theme_added_by'] == 'existing-user'
    assert data['youtube_theme_edited_by'] == '1234'
    assert contributor_data['1234'] == {
        'items_added': 0,
        'items_edited': 1,
    }
    assert (tmp_path / 'duplicate.md').read_text() == 'This item already exists in the database.'
    assert (tmp_path / 'auto_close.md').read_text() == updater.SAME_YOUTUBE_URL_CLOSE_MESSAGE


def test_clean_old_data_handles_missing_and_present_igdb_id():
    """Test game cleanup with and without legacy igdb_id values."""
    data_with_legacy_id = {'id': 1, 'igdb_id': 1}
    updater.clean_old_data(data=data_with_legacy_id, item_type='game')
    assert data_with_legacy_id == {'id': 1}

    data_without_legacy_id = {'id': 1}
    updater.clean_old_data(data=data_without_legacy_id, item_type='game')
    assert data_without_legacy_id == {'id': 1}


def test_update_contributor_info_increments_existing_original(tmp_path, monkeypatch):
    """Test original submissions increment items_added for existing contributors."""
    contributor_dir = tmp_path / 'database' / 'games'
    contributor_dir.mkdir(parents=True)
    contributor_file = contributor_dir / 'contributors.json'
    contributor_file.write_text(json.dumps({
        '1234': {
            'items_added': 1,
            'items_edited': 2,
        },
    }))
    monkeypatch.setenv('ISSUE_AUTHOR_USER_ID', '1234')

    updater.update_contributor_info(original=True, base_dir=str(contributor_dir / 'igdb'))

    contributor_data = json.loads(contributor_file.read_text())
    assert contributor_data['1234'] == {
        'items_added': 2,
        'items_edited': 2,
    }


def test_update_contributor_info_increments_existing_edit(tmp_path, monkeypatch):
    """Test edits increment items_edited for existing contributors."""
    contributor_dir = tmp_path / 'database' / 'games'
    contributor_dir.mkdir(parents=True)
    contributor_file = contributor_dir / 'contributors.json'
    contributor_file.write_text(json.dumps({
        '1234': {
            'items_added': 1,
            'items_edited': 2,
        },
    }))
    monkeypatch.setenv('ISSUE_AUTHOR_USER_ID', '1234')

    updater.update_contributor_info(original=False, base_dir=str(contributor_dir / 'igdb'))

    contributor_data = json.loads(contributor_file.read_text())
    assert contributor_data['1234'] == {
        'items_added': 1,
        'items_edited': 3,
    }


@pytest.mark.parametrize('database_url', [
    'https://www.imdb.com/title/tt0055662/',
    'https://www.youtube.com/watch?v=WXdHU28e3mM',
    'https://example.com/?url=https://www.themoviedb.org/tv/1930',
    'https://themoviedb.org/tv/1930invalid',
])
def test_process_issue_update_reports_unsupported_database_url(
        tmp_path, monkeypatch, mock_youtube_api, youtube_url, database_url):
    """The workflow reports one actionable error and omits item metadata for invalid links."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(updater, 'process_item_id', lambda **kwargs: pytest.fail('unexpected database lookup'))

    result = updater.process_issue_update(
        database_url=database_url,
        youtube_url=youtube_url,
    )

    assert result is False
    exceptions = (tmp_path / 'exceptions.md').read_text()
    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert exceptions.count('Exception Occurred') == 1
    assert comment.count('Exception Occurred') == 1
    assert 'Invalid Database URL. Use an HTTPS link to a TMDB' in exceptions
    assert 'examples in the request form.' in comment
    assert '| youtube_theme_url |' not in comment


def test_process_issue_update_writes_author_badges_first(tmp_path, monkeypatch, mock_youtube_api, youtube_url):
    """Test issue update comments start with the author badges."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('GITHUB_REPOSITORY', 'Themerr/ThemerrDB')
    monkeypatch.setenv('ISSUE_AUTHOR_LOGIN', 'octocat')

    result = updater.process_issue_update(
        database_url='https://example.com/nope',
        youtube_url=youtube_url,
    )

    expected_contribution_badge = updater._build_issue_author_badge(
        badge_type='contributions',
        author='octocat',
        repository='Themerr/ThemerrDB',
    )
    expected_rejection_badge = updater._build_issue_author_badge(
        badge_type='rejections',
        author='octocat',
        repository='Themerr/ThemerrDB',
    )
    query = 'repo%3AThemerr%2FThemerrDB%20is%3Aopen%20is%3Aissue%20label%3Arequest-theme%20author%3Aoctocat'
    expected_open_requests_badge = (
        f'[![open requests](https://img.shields.io/github/issues-search?'
        f'query={query}&style=for-the-badge&label=open%20requests&color=blue)]'
        f'(https://github.com/Themerr/ThemerrDB/issues?q={query})'
    )
    expected_badges = f'{expected_contribution_badge} {expected_rejection_badge} {expected_open_requests_badge}'
    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert result is False
    assert comment.startswith(f'{expected_badges}\n\n')
    assert 'Exception Occurred' in comment


def test_process_issue_update_reports_invalid_supplied_youtube_url(
        tmp_path, monkeypatch, issue_update_args, mock_igdb_api):
    """Test supplied invalid YouTube URLs are written to the issue comment."""
    monkeypatch.chdir(tmp_path)

    result = updater.process_issue_update(
        database_url='https://www.igdb.com/games/goldeneye-007',
        youtube_url='https://www.youtube.com/watch?v=invalid',
    )

    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert result is False
    assert 'Could not extract video ID from URL' in comment
    assert '| Submitted | Unavailable | :grey_question: Unknown (invalid YouTube link) |' in comment
    assert not (tmp_path / 'database').exists()


def test_process_issue_update_reports_tmdb_not_found_in_comment(
        tmp_path,
        monkeypatch,
        issue_update_args,
        mock_youtube_api,
        youtube_url,
):
    """An issue-update TMDB 404 is reported and leaves the stored record intact."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('TMDB_API_KEY_V3', 'test-key')
    item_dir = tmp_path / updater.databases['movie']['path']
    item_dir.mkdir(parents=True)
    item_file = item_dir / '42903.json'
    contents = '{"id": 42903}\n'
    item_file.write_text(contents, encoding='utf-8')

    response = MagicMock()
    response.status_code = 404
    monkeypatch.setattr(updater, 'requests_loop', lambda **kwargs: response)

    result = updater.process_issue_update(
        database_url='https://www.themoviedb.org/movie/42903-missing',
        youtube_url=youtube_url,
    )

    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert result is False
    assert 'Error processing TMDB url: movie id 42903 not found or unavailable' in comment
    assert item_file.read_text(encoding='utf-8') == contents


@pytest.mark.parametrize('database_url,provider_error', [
    ('https://www.themoviedb.org/movie/42903', 'Error processing TMDB url: movie id 42903 not found or unavailable'),
    ('https://www.igdb.com/games/missing', 'Error getting game id'),
])
def test_process_issue_update_reports_both_lookup_failures(
        tmp_path, monkeypatch, issue_update_args, mock_igdb_api, youtube_url, database_url, provider_error):
    """The comment records both provider and YouTube errors when neither lookup succeeds."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('TMDB_API_KEY_V3', 'test-key')
    monkeypatch.setattr(updater, 'requests_loop', lambda **kwargs: MagicMock(status_code=404))
    monkeypatch.setattr(updater, '_lookup_youtube_video', lambda video_id: None)

    assert updater.process_issue_update(database_url=database_url, youtube_url=youtube_url) is False

    comment = (tmp_path / 'comment.md').read_text(encoding='utf-8')
    assert provider_error in comment
    assert 'Video not found or unavailable' in comment
    assert '| Submitted |' in comment
    assert not (tmp_path / 'title.md').exists()
    assert not (tmp_path / 'database').exists()


def mock_youtube_build(monkeypatch, response=None, exception=None):
    """Patch googleapiclient discovery build with a fake YouTube service."""
    class Request:
        def execute(self):
            if exception:
                raise exception
            return response

    class Videos:
        def list(self, part, id):
            assert part == 'snippet,contentDetails,status'
            assert len(id) == 11
            return Request()

    class YouTube:
        def videos(self):
            return Videos()

    def build(service_name, version, **kwargs):
        assert service_name == 'youtube'
        assert version == 'v3'
        assert kwargs == {'developerKey': 'youtube-key'}
        return YouTube()

    monkeypatch.setattr(updater, 'build', build)


def test_check_youtube_reports_unknown_availability_without_api_key(monkeypatch, youtube_url):
    """Test that check_youtube rejects requests when the API key is missing."""
    monkeypatch.delenv('YOUTUBE_API_KEY', raising=False)

    review = updater.check_youtube(data={'youtube_theme_url': youtube_url})

    assert review == updater.YouTubeReview(
        youtube_url,
        updater.YouTubeAvailability('Unknown (YouTube lookup failed)'),
        found=False,
        errors=('YOUTUBE_API_KEY environment variable is not set',),
    )


@pytest.mark.parametrize('response,available_regions,error_text', [
    ({'items': []}, ':x: None (video unavailable)', 'Video not found or unavailable'),
    ({'items': [{}, {}]}, ':grey_question: Unknown (YouTube lookup failed)', 'multiple videos found'),
])
def test_check_youtube_rejects_bad_api_results(monkeypatch, youtube_url, response, available_regions, error_text):
    """Test YouTube API responses that cannot identify exactly one video."""
    monkeypatch.setenv('YOUTUBE_API_KEY', 'youtube-key')
    mock_youtube_build(monkeypatch=monkeypatch, response=response)

    review = updater.check_youtube(data={'youtube_theme_url': youtube_url})

    assert not review.found
    assert review.url == youtube_url
    assert review.availability.description == available_regions
    assert error_text in review.errors[0]


def test_check_youtube_collects_validation_errors_and_returns_canonical_url(monkeypatch, youtube_url):
    """Test that validation errors are collected with the canonical URL."""
    monkeypatch.setenv('YOUTUBE_API_KEY', 'youtube-key')
    mock_youtube_build(
        monkeypatch=monkeypatch,
        response={
            'items': [
                {
                    'contentDetails': {
                        'duration': 'PT10S',
                        'contentRating': {
                            'ytRating': 'ytAgeRestricted',
                        },
                    },
                    'status': {
                        'privacyStatus': 'private',
                    },
                },
            ],
        },
    )

    review = updater.check_youtube(data={'youtube_theme_url': youtube_url})

    assert review.found
    assert review.url == youtube_url
    assert review.availability.description == ':x: None (private video)'
    assert review.duration == ':x: 0:10 (F)'
    assert review.errors == (
        'YouTube validation failed: Video is age-restricted on YouTube.',
        'YouTube validation failed: Video is too short: 10s (minimum 15s).',
        'YouTube validation failed: Video must be public or unlisted (current status: private).',
    )


@pytest.mark.parametrize('status,reason,available_regions', [
    (403, 'quota exceeded', ':grey_question: Unknown (YouTube lookup failed)'),
    (404, 'video not found', ':x: None (video unavailable)'),
])
def test_check_youtube_handles_http_error(monkeypatch, youtube_url, status, reason, available_regions):
    """Distinguish a missing video from a failed YouTube API request."""
    monkeypatch.setenv('YOUTUBE_API_KEY', 'youtube-key')
    error = updater.HttpError(resp=MagicMock(status=status, reason=reason), content=b'{}')
    mock_youtube_build(monkeypatch=monkeypatch, exception=error)

    review = updater.check_youtube(data={'youtube_theme_url': youtube_url})

    assert not review.found
    assert review.availability.description == available_regions
    assert review.errors == (f'YouTube API error: {reason}',)


def test_check_youtube_handles_unexpected_error(monkeypatch, youtube_url):
    """Test that unexpected YouTube API errors are reported."""
    monkeypatch.setenv('YOUTUBE_API_KEY', 'youtube-key')
    mock_youtube_build(monkeypatch=monkeypatch, exception=RuntimeError('service failed'))

    review = updater.check_youtube(data={'youtube_theme_url': youtube_url})

    assert not review.found
    assert review.availability.description == ':grey_question: Unknown (YouTube lookup failed)'
    assert review.errors == ('service failed',)


@pytest.mark.parametrize('privacy', ['public', 'unlisted'])
def test_check_youtube_accepts_accessible_video(monkeypatch, youtube_url, privacy):
    """Accessible public and unlisted videos must not produce validation exceptions."""
    monkeypatch.setenv('YOUTUBE_API_KEY', 'youtube-key')
    mock_youtube_build(
        monkeypatch=monkeypatch,
        response={'items': [{
            'contentDetails': {'duration': 'PT15S'},
            'status': {'privacyStatus': privacy},
        }]},
    )

    review = updater.check_youtube(data={'youtube_theme_url': youtube_url})
    assert review == updater.YouTubeReview(
        youtube_url,
        updater.YouTubeAvailability('Worldwide', updater.YouTubeAvailabilityLevel.WORLDWIDE),
        found=True,
        duration=':green_circle: 0:15 (A)',
        availability_details={
            'video_id': youtube_url.split('=')[1], 'status': 'available', 'privacy_status': privacy,
            'embeddable': None, 'age_restricted': False, 'region_restriction': {},
        },
    )
