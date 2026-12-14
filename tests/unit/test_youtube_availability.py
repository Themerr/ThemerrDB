"""Tests for the daily theme availability refresh and Pages report."""

from datetime import datetime, timezone
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from src import updater


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write_theme(item_type, data):
    path = Path(updater.databases[item_type]['path']) / f'{data["id"]}.json'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding='utf-8')
    return path


def mock_youtube(monkeypatch, *responses):
    build = Mock()
    list_videos = build.return_value.videos.return_value.list
    list_videos.return_value.execute.side_effect = responses
    monkeypatch.setattr(updater, 'build', build)
    return build, list_videos


def test_daily_availability_reports_and_recovers_themes(tmp_path, monkeypatch, daily_update_args):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('YOUTUBE_API_KEY', 'test-key')
    clock = Mock()
    clock.now.return_value = datetime(2026, 12, 6, tzinfo=timezone.utc)
    monkeypatch.setattr(updater, 'datetime', clock)
    restricted = {
        'id': 'restricted0',
        'status': {'privacyStatus': 'unlisted', 'embeddable': False},
        'contentDetails': {
            'contentRating': {'ytRating': 'ytAgeRestricted'},
            'regionRestriction': {'allowed': ['GB', 'CA']},
        },
    }
    restored = {'id': 'missing0000', 'status': {'privacyStatus': 'public', 'embeddable': True}}
    build, list_videos = mock_youtube(
        monkeypatch,
        {'pageInfo': {'totalResults': 1}, 'items': [restricted]},
        {'pageInfo': {'totalResults': 2}, 'items': [restored, {
            **restricted,
            'contentDetails': {**restricted['contentDetails'], 'regionRestriction': {'allowed': ['CA', 'GB']}},
        }]},
    )
    movie_url = 'https://www.youtube.com/watch?v=missing0000'
    movie = write_theme('movie', {'id': 710, 'imdb_id': 'tt0113189', 'title': 'GoldenEye',
                                  'youtube_theme_url': movie_url})
    game = write_theme('game', {'id': 1638, 'name': 'GoldenEye', 'youtube_theme_url': 'https://youtu.be/missing0000'})
    tv = write_theme('tv_show', {'id': 123, 'name': 'A Show', 'youtube_theme_url': 'https://youtu.be/restricted0'})
    imdb = Path(updater.imdb_path) / 'tt0113189.json'
    report_path = Path('database/unavailable_themes.json')
    field = 'youtube_theme_availability'

    updater._update_youtube_availability()

    build.assert_called_once_with('youtube', 'v3', developerKey='test-key')
    list_videos.assert_called_once()
    assert list_videos.call_args.kwargs['id'] == 'missing0000,restricted0'
    assert list_videos.call_args.kwargs['part'] == 'contentDetails,status'
    assert read_json(movie) == read_json(imdb)
    assert read_json(movie)[field] == read_json(game)[field] == {
        'video_id': 'missing0000', 'status': 'unavailable', 'reason': 'not_returned',
        'checked_on': '2026-12-06', 'changed_on': '2026-12-06',
    }
    assert read_json(tv)[field] == {
        'video_id': 'restricted0', 'status': 'available', 'privacy_status': 'unlisted', 'embeddable': False,
        'age_restricted': True, 'region_restriction': {'allowed': ['CA', 'GB']},
        'checked_on': '2026-12-06', 'changed_on': '2026-12-06',
    }
    report = read_json(report_path)
    assert report['videos_checked'] == report['videos_total'] == 2
    assert [(item['item_type'], item['id']) for item in report['items']] == [('game', 1638), ('movie', 710)]
    assert report['items'][1]['youtube_theme_url'] == movie_url

    clock.now.return_value = datetime(2026, 12, 12, tzinfo=timezone.utc)
    updater._update_youtube_availability()
    list_videos.assert_called_once()
    assert read_json(report_path) == report

    clock.now.return_value = datetime(2026, 12, 13, tzinfo=timezone.utc)
    updater._update_youtube_availability()

    assert read_json(movie)['youtube_theme_url'] == movie_url
    assert read_json(movie)[field]['status'] == 'available'
    assert read_json(movie)[field]['changed_on'] == '2026-12-13'
    assert read_json(tv)[field]['checked_on'] == '2026-12-13'
    assert read_json(tv)[field]['changed_on'] == '2026-12-06'
    assert read_json(report_path) == {'videos_checked': 2, 'videos_total': 2, 'items': []}


def test_report_reuses_cached_results_without_key_and_ignores_replaced_video(tmp_path, monkeypatch, daily_update_args):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv('YOUTUBE_API_KEY', raising=False)
    build, _ = mock_youtube(monkeypatch)
    cached = {
        'video_id': 'missing0000', 'checked_on': '2026-12-06', 'changed_on': '2026-12-06',
        'status': 'unavailable', 'reason': 'not_returned',
    }
    field = 'youtube_theme_availability'
    old_theme = {'id': 1638, 'name': 'GoldenEye', 'youtube_theme_url': 'https://youtu.be/missing0000', field: cached}
    replaced = write_theme('game', old_theme | {'youtube_theme_url': 'https://youtu.be/replaced000'})
    remaining = write_theme('tv_show', old_theme | {'id': 123, 'name': 'A Show'})
    (replaced.parent / 'notes.json').write_text('[]', encoding='utf-8')

    updater._update_youtube_availability()

    build.assert_not_called()
    assert field not in read_json(replaced)
    assert read_json(remaining)[field] == cached
    report = read_json(Path('database/unavailable_themes.json'))
    assert report['videos_checked'] == 1
    assert report['videos_total'] == 2
    assert [item['id'] for item in report['items']] == [123]


@pytest.mark.parametrize('failure', [
    RuntimeError('request included test-key'),
    {'pageInfo': {'totalResults': 1}, 'items': []},
    {'pageInfo': {'totalResults': 1}, 'items': [{'id': 'unexpected0'}]},
])
def test_availability_refresh_caps_batches_and_keeps_previous_results_on_failure(monkeypatch, capsys, failure):
    clock = Mock()
    clock.now.return_value = datetime(2026, 12, 13, tzinfo=timezone.utc)
    monkeypatch.setattr(updater, 'datetime', clock)
    build, list_videos = mock_youtube(monkeypatch, {'pageInfo': {'totalResults': 0}}, failure)
    video_ids = [f'{index:011d}' for index in range(351)]
    previous = {'status': 'available', 'checked_on': '2026-12-01', 'changed_on': '2026-12-01'}
    snapshots = {video_id: previous for video_id in video_ids[2:]}

    updater._refresh_youtube_availability(snapshots, video_ids, 'test-key')

    assert build.call_count == 1
    assert [call.kwargs['id'].split(',') for call in list_videos.call_args_list] == [video_ids[:50], video_ids[50:100]]
    assert snapshots[video_ids[0]]['reason'] == 'not_returned'
    assert snapshots[video_ids[49]]['checked_on'] == '2026-12-13'
    assert snapshots[video_ids[50]] == snapshots[video_ids[100]] == previous
    output = capsys.readouterr().out
    assert 'YouTube availability refresh stopped' in output
    assert 'test-key' not in output


@pytest.mark.parametrize('privacy,regions,expected_status,reason', [
    ('private', {}, 'unavailable', 'private'),
    ('public', {'allowed': []}, 'unavailable', 'blocked_worldwide'),
    ('public', {'blocked': []}, 'available', None),
    ('public', {'blocked': ['US']}, 'available', None),
])
def test_availability_snapshot_distinguishes_global_unavailability(privacy, regions, expected_status, reason):
    details = updater._youtube_availability_details('videoid0000', {
        'status': {'privacyStatus': privacy},
        'contentDetails': {'regionRestriction': regions},
    })
    assert details['status'] == expected_status
    assert details.get('reason') == reason
    assert details['region_restriction'] == ({} if regions == {'blocked': []} else regions)


def test_availability_snapshot_resets_change_date_for_a_different_video():
    previous = {
        'video_id': 'oldvideoid0', 'status': 'available', 'checked_on': '2026-12-13', 'changed_on': '2026-12-01',
    }
    current = {'video_id': 'newvideoid0', 'status': 'available'}

    assert updater._youtube_availability_snapshot(current, previous, '2026-12-14') == {
        **current, 'checked_on': '2026-12-14', 'changed_on': '2026-12-14',
    }
