"""Exercise staging with mocked network calls and locally encoded silence."""

# standard imports
from contextlib import nullcontext
import importlib.util
import json
from pathlib import Path
import socket
import sys
from types import SimpleNamespace

# lib imports
import av
import pytest


_SCRIPT = Path(__file__).resolve().parents[2] / 'scripts' / 'stage_theme_audio.py'
_SPEC = importlib.util.spec_from_file_location('stage_theme_audio', _SCRIPT)
stage_theme_audio = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(stage_theme_audio)

_URL = 'https://www.youtube.com/watch?v=abcdefghijk'
_BASENAME = '123-abcdefghijk'


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError('Network access is forbidden in staging tests')

    monkeypatch.setattr(socket.socket, 'connect', blocked)


@pytest.fixture(params=[
    'mp4a',
    'opus',
])
def encoded_audio(tmp_path, request):
    codec = request.param
    extension = 'm4a' if codec == 'mp4a' else 'webm'
    path = tmp_path / f'silence.{extension}'
    with av.open(str(path), mode='w') as container:
        stream = container.add_stream('aac' if codec == 'mp4a' else 'libopus', rate=48000)
        stream.cctx.layout = 'mono'
        for offset in range(0, 96000, 960):
            frame = av.AudioFrame(format='fltp', layout='mono', samples=960)
            frame.sample_rate = 48000
            frame.pts = offset
            for plane in frame.planes:
                plane.update(bytes(plane.buffer_size))
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    return {
        'payload': path.read_bytes(),
        'format': {
            'vcodec': 'none',
            'acodec': 'mp4a.40.2' if codec == 'mp4a' else 'opus',
            'ext': extension,
            'url': 'https://audio.invalid/stream',
            'filesize': path.stat().st_size,
            'http_headers': {'Referer': 'https://www.youtube.com/'},
        },
        'codec': codec,
    }


def mock_download(monkeypatch, video, payload=b'', error=None, write_file=True):
    seen = {}

    def extract_info(self, **kwargs):
        seen['extract'] = kwargs
        return video

    def process_info(self, info):
        seen['params'] = dict(self.params)
        seen['info'] = info
        path = Path(self.prepare_filename(info))
        seen['path'] = path
        if write_file:
            path.write_bytes(payload)
        if error:
            raise error

    monkeypatch.setattr(stage_theme_audio.yt_dlp.YoutubeDL, 'extract_info', extract_info)
    monkeypatch.setattr(stage_theme_audio.yt_dlp.YoutubeDL, 'process_info', process_info)
    return seen


@pytest.mark.parametrize('prefer_mp4a,expected', [
    (
        True,
        'aac-largest',
    ),
    (
        False,
        'opus-largest',
    ),
])
def test_selection_matches_themerr(prefer_mp4a, expected):
    video = {'formats': [
        {
            'vcodec': 'h264',
            'acodec': 'mp4a',
            'url': 'video',
            'filesize': 10000,
        },
        {
            'vcodec': 'none',
            'acodec': 'mp4a.40.2',
            'url': 'aac-smaller',
            'filesize': 100,
        },
        {
            'vcodec': 'none',
            'acodec': 'mp4a.40.2',
            'url': 'aac-largest',
            'filesize_approx': 200,
        },
        {
            'format': 'audio only',
            'acodec': 'opus',
            'url': 'opus-largest',
            'abr': 300,
        },
        {
            'vcodec': 'none',
            'acodec': 'vorbis',
            'url': 'unsupported',
            'filesize': 10000,
        },
        {
            'vcodec': 'none',
            'acodec': 'mp4a',
            'filesize': 10000,
        },
    ]}
    assert stage_theme_audio._select_audio(video, prefer_mp4a)['url'] == expected


def test_complete_native_audio_is_staged(monkeypatch, tmp_path, encoded_audio):
    video = {
        'duration': 2,
        'formats': [encoded_audio['format']],
    }
    seen = mock_download(monkeypatch, video, encoded_audio['payload'])
    staging_dir = tmp_path / 'staging'

    destination = stage_theme_audio._download_audio(_URL, staging_dir, _BASENAME, True)

    assert destination == staging_dir / f"{_BASENAME}.{encoded_audio['format']['ext']}"
    assert destination.read_bytes() == encoded_audio['payload']
    assert list(staging_dir.iterdir()) == [destination]
    assert seen['extract'] == {
        'url': _URL,
        'download': False,
    }
    assert seen['info']['http_headers'] == encoded_audio['format']['http_headers']
    assert seen['params']['skip_unavailable_fragments'] is False
    assert seen['params']['fixup'] == 'never'
    assert seen['params']['noplaylist'] is True
    assert seen['params']['logtostderr'] is True
    assert seen['params']['retries'] == 3
    assert seen['params']['fragment_retries'] == 3
    assert not seen['path'].parent.exists()


def test_real_ytdlp_pipeline_downloads_only_selected_audio(monkeypatch, tmp_path, encoded_audio):
    video = {
        'id': 'abcdefghijk',
        'title': 'Local silence fixture',
        'duration': 2,
        'formats': [encoded_audio['format']],
    }
    seen = []

    def extract_info(self, **kwargs):
        return video

    def download(self, filename, info, **kwargs):
        seen.append(info['url'])
        assert info['vcodec'] == 'none'
        Path(filename).write_bytes(encoded_audio['payload'])
        return (
            True,
            True,
        )

    monkeypatch.setattr(stage_theme_audio.yt_dlp.YoutubeDL, 'extract_info', extract_info)
    monkeypatch.setattr(stage_theme_audio.yt_dlp.YoutubeDL, 'dl', download)
    staging_dir = tmp_path / 'staging'
    destination = stage_theme_audio._download_audio(_URL, staging_dir, _BASENAME, True)
    assert destination.read_bytes() == encoded_audio['payload']
    assert seen == [encoded_audio['format']['url']]
    assert list(staging_dir.iterdir()) == [destination]


@pytest.mark.parametrize('audio_count,video_count', [
    (
        0,
        0,
    ),
    (
        2,
        0,
    ),
    (
        1,
        1,
    ),
])
def test_validation_rejects_non_audio_only_containers(monkeypatch, audio_count, video_count):
    container = SimpleNamespace(streams=SimpleNamespace(
        audio=[object()] * audio_count,
        video=[object()] * video_count,
    ))
    monkeypatch.setattr(stage_theme_audio.av, 'open', lambda _: nullcontext(container))
    with pytest.raises(ValueError, match='only one audio stream'):
        stage_theme_audio._validate_audio(Path('unused.m4a'), 2, 'mp4a')


def test_validation_rejects_header_only_short_audio(monkeypatch):
    container = SimpleNamespace(
        streams=SimpleNamespace(
            audio=[SimpleNamespace(codec_context=SimpleNamespace(name='aac', options={}))],
            video=[],
        ),
        decode=lambda _: iter(()),
    )
    monkeypatch.setattr(stage_theme_audio.av, 'open', lambda _: nullcontext(container))
    with pytest.raises(ValueError, match='Incomplete theme audio'):
        stage_theme_audio._validate_audio(Path('unused.m4a'), 1, 'mp4a')


@pytest.mark.parametrize('failure', [
    'fragment',
    'size',
    'empty',
    'missing-file',
    'corrupt',
    'duration',
    'codec',
])
def test_failed_downloads_leave_no_staged_audio(monkeypatch, tmp_path, encoded_audio, failure):
    fmt = dict(encoded_audio['format'])
    payload = encoded_audio['payload']
    if failure == 'size':
        fmt['filesize'] += 1
    elif failure in (
        'empty',
        'corrupt',
    ):
        payload = b'' if failure == 'empty' else b'broken audio'
        fmt['filesize'] = len(payload)
    elif failure == 'codec':
        fmt['acodec'] = 'opus' if encoded_audio['codec'] == 'mp4a' else 'mp4a.40.2'
    video = {
        'duration': 10 if failure == 'duration' else 2,
        'formats': [fmt],
    }
    mock_download(
        monkeypatch,
        video,
        payload,
        error=stage_theme_audio.yt_dlp.utils.DownloadError('fragment unavailable') if failure == 'fragment' else None,
        write_file=failure != 'missing-file',
    )
    staging_dir = tmp_path / 'staging'

    with pytest.raises((
        stage_theme_audio.yt_dlp.utils.DownloadError,
        av.FFmpegError,
        OSError,
        ValueError,
    )):
        stage_theme_audio._download_audio(_URL, staging_dir, _BASENAME, True)
    assert not list(staging_dir.iterdir())


@pytest.mark.parametrize('video', [
    None,
    {'entries': []},
    {'duration': 2},
    {
        'duration': 2,
        'formats': [{
            'vcodec': 'h264',
            'acodec': 'mp4a.40.2',
            'url': 'https://video.invalid',
        }],
    },
])
def test_missing_audio_is_rejected(monkeypatch, tmp_path, video):
    seen = mock_download(monkeypatch, video)
    staging_dir = tmp_path / 'staging'
    with pytest.raises(ValueError):
        stage_theme_audio._download_audio(_URL, staging_dir, _BASENAME, True)
    assert 'path' not in seen
    assert not list(staging_dir.iterdir())


@pytest.mark.parametrize('duration', [
    None,
    0,
    -1,
    float('inf'),
    float('nan'),
])
def test_unverifiable_duration_rejected_before_downloading(monkeypatch, tmp_path, duration):
    seen = mock_download(monkeypatch, {'duration': duration})
    staging_dir = tmp_path / 'staging'
    with pytest.raises(ValueError, match='source duration'):
        stage_theme_audio._download_audio(_URL, staging_dir, _BASENAME, True)
    assert 'path' not in seen
    assert not list(staging_dir.iterdir())


def test_live_video_rejected_before_downloading(monkeypatch, tmp_path):
    seen = mock_download(monkeypatch, {
        'duration': 2,
        'is_live': True,
    })
    with pytest.raises(ValueError, match='video is live'):
        stage_theme_audio._download_audio(_URL, tmp_path, _BASENAME, True)
    assert 'path' not in seen


def test_metadata_cannot_escape_download_directory(monkeypatch, tmp_path, encoded_audio):
    fmt = {
        **encoded_audio['format'],
        'ext': '../../escaped',
    }
    seen = mock_download(monkeypatch, {
        'duration': 2,
        'formats': [fmt],
    })
    staging_dir = tmp_path / 'staging'
    with pytest.raises(ValueError, match='Unsupported audio container'):
        stage_theme_audio._download_audio(_URL, staging_dir, _BASENAME, True)
    assert 'path' not in seen
    assert not list(staging_dir.iterdir())


def test_existing_download_is_preserved(monkeypatch, tmp_path, encoded_audio):
    seen = mock_download(monkeypatch, {
        'duration': 2,
        'formats': [encoded_audio['format']],
    }, encoded_audio['payload'])
    destination = tmp_path / f"{_BASENAME}.{encoded_audio['format']['ext']}"
    destination.write_bytes(b'previous review')
    with pytest.raises(FileExistsError):
        stage_theme_audio._download_audio(_URL, tmp_path, _BASENAME, True)
    assert destination.read_bytes() == b'previous review'
    assert 'path' not in seen
    assert list(tmp_path.glob('.theme-audio-*')) == []


def test_copy_failure_removes_only_its_partial_file(monkeypatch, tmp_path):
    source = tmp_path / 'source.m4a'
    source.write_bytes(b'audio')
    destination = tmp_path / 'staged.m4a'

    def failed_copy(incoming, output):
        output.write(b'partial')
        raise OSError('disk full')

    monkeypatch.setattr(stage_theme_audio.shutil, 'copyfileobj', failed_copy)
    with pytest.raises(OSError, match='disk full'):
        stage_theme_audio._copy_audio(source, destination, source_directory=tmp_path)
    assert not destination.exists()
    assert source.read_bytes() == b'audio'


@pytest.mark.parametrize('relative_source', [
    False,
    True,
])
def test_copy_accepts_audio_within_source_directory(monkeypatch, tmp_path, relative_source):
    source_directory = tmp_path / 'allowed'
    source = source_directory / 'nested' / 'source.m4a'
    source.parent.mkdir(parents=True)
    source.write_bytes(b'local audio')
    destination = tmp_path / 'staging' / 'review.m4a'
    monkeypatch.chdir(source_directory)
    source_argument = source.relative_to(source_directory) if relative_source else source

    stage_theme_audio._copy_audio(source_argument, destination, source_directory=source_directory)

    assert destination.read_bytes() == b'local audio'


@pytest.mark.parametrize('relative_source', [
    False,
    True,
])
def test_copy_rejects_source_outside_permitted_directory(monkeypatch, tmp_path, relative_source):
    source_directory = tmp_path / 'allowed'
    source_directory.mkdir()
    sibling = tmp_path / 'allowed-sibling'
    sibling.mkdir()
    source = sibling / 'source.m4a'
    source.write_bytes(b'outside audio')
    destination = tmp_path / 'staging' / 'review.m4a'
    monkeypatch.chdir(source_directory)
    source_argument = Path('..') / sibling.name / source.name if relative_source else source

    with pytest.raises(ValueError, match='inside its permitted directory'):
        stage_theme_audio._copy_audio(source_argument, destination, source_directory=source_directory)

    assert not destination.parent.exists()
    assert source.read_bytes() == b'outside audio'


@pytest.mark.parametrize('inside', [
    False,
    True,
])
def test_copy_checks_canonical_directory_link_target(tmp_path, inside):
    source_directory = tmp_path / 'allowed'
    source_directory.mkdir()
    target = source_directory / 'nested' if inside else tmp_path / 'allowed-sibling'
    target.mkdir()
    source = target / 'source.m4a'
    source.write_bytes(b'linked audio')
    link = source_directory / 'link'
    if sys.platform == 'win32':
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)
    destination = tmp_path / 'staging' / 'review.m4a'

    if inside:
        stage_theme_audio._copy_audio(link / source.name, destination, source_directory=source_directory)
        assert destination.read_bytes() == b'linked audio'
    else:
        with pytest.raises(ValueError, match='inside its permitted directory'):
            stage_theme_audio._copy_audio(link / source.name, destination, source_directory=source_directory)
        assert not destination.parent.exists()
    assert source.read_bytes() == b'linked audio'


def test_copy_rejects_directory_source(tmp_path):
    source = tmp_path / 'directory.m4a'
    source.mkdir()
    destination = tmp_path / 'staging' / 'review.m4a'
    with pytest.raises(ValueError, match='regular file'):
        stage_theme_audio._copy_audio(source, destination, source_directory=tmp_path)
    assert not destination.parent.exists()


def test_cli_download_defaults_and_override(monkeypatch, tmp_path, capsys):
    seen = []

    def download(url, staging_dir, basename, prefer_mp4a):
        seen.append((
            url,
            staging_dir,
            basename,
            prefer_mp4a,
        ))
        return staging_dir / f'{basename}.m4a'

    monkeypatch.setattr(stage_theme_audio, '_download_audio', download)
    monkeypatch.setenv('DOCUMENTS', str(tmp_path))
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '123',
        _URL,
    ])
    stage_theme_audio.main()
    staging_dir = tmp_path / 'Codex' / 'ThemerrDB' / 'theme-review-audio'
    assert seen[-1] == (
        _URL,
        staging_dir,
        _BASENAME,
        True,
    )
    assert capsys.readouterr().out.strip() == str(staging_dir / f'{_BASENAME}.m4a')

    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '123',
        _URL,
        '--staging-dir',
        str(tmp_path),
        '--no-prefer-mp4a',
    ])
    stage_theme_audio.main()
    assert seen[-1] == (
        _URL,
        tmp_path,
        _BASENAME,
        False,
    )


@pytest.mark.parametrize('issue,url', [
    (
        '0',
        _URL,
    ),
    (
        '-1',
        _URL,
    ),
    (
        '123',
        'https://www.youtube.com/watch?v=abcdefghijk&list=playlist',
    ),
    (
        '123',
        'https://www.youtube.com/watch?v=../../file',
    ),
    (
        '123',
        'https://youtube.invalid/watch?v=abcdefghijk',
    ),
])
def test_cli_rejects_invalid_identifiers(monkeypatch, issue, url):
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        issue,
        url,
    ])
    with pytest.raises(SystemExit) as error:
        stage_theme_audio.main()
    assert error.value.code == 2


def test_cli_keeps_local_file_support_and_refuses_overwrite(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / 'source.m4a'
    source.write_bytes(b'local audio')
    staging_dir = tmp_path / 'staging'
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '123',
        _URL,
        str(source),
        '--staging-dir',
        str(staging_dir),
    ])
    stage_theme_audio.main()
    destination = staging_dir / f'{_BASENAME}.m4a'
    assert destination.read_bytes() == source.read_bytes()
    assert capsys.readouterr().out.strip() == str(destination)
    with pytest.raises(SystemExit) as error:
        stage_theme_audio.main()
    assert error.value.code == 1
    assert destination.read_bytes() == b'local audio'


def test_cli_rejects_local_source_outside_working_directory(monkeypatch, tmp_path, capsys):
    source = tmp_path / 'source.m4a'
    source.write_bytes(b'outside audio')
    working_directory = tmp_path / 'working'
    working_directory.mkdir()
    monkeypatch.chdir(working_directory)
    destination_directory = tmp_path / 'staging'
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '123',
        _URL,
        str(source),
        '--staging-dir',
        str(destination_directory),
    ])

    with pytest.raises(SystemExit) as error:
        stage_theme_audio.main()

    assert error.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ''
    assert 'inside its permitted directory' in captured.err
    assert not destination_directory.exists()
    assert source.read_bytes() == b'outside audio'


def test_cli_download_failure_reports_an_error(monkeypatch, tmp_path, capsys):
    def failed_download(*args):
        raise stage_theme_audio.yt_dlp.utils.DownloadError('unavailable')

    monkeypatch.setattr(stage_theme_audio, '_download_audio', failed_download)
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '123',
        _URL,
        '--staging-dir',
        str(tmp_path),
    ])
    with pytest.raises(SystemExit) as error:
        stage_theme_audio.main()
    assert error.value.code == 1
    captured = capsys.readouterr()
    assert captured.out == ''
    assert 'unavailable' in captured.err


def test_cli_loads_repository_file_and_downloads_each_video_once(monkeypatch, tmp_path, capsys, encoded_audio):
    repository = tmp_path / 'repository'
    repository.mkdir()
    review_file = repository / 'theme-review-urls.json'
    other_url = 'https://www.youtube.com/watch?v=123456789_-'
    review_file.write_text(json.dumps({
        _URL: [
            123,
            456,
            123,
        ],
        other_url: [789],
    }), encoding='utf-8-sig')
    working_directory = tmp_path / 'working'
    working_directory.mkdir()
    (working_directory / review_file.name).write_text('invalid JSON', encoding='utf-8')
    assert stage_theme_audio._REVIEW_URLS_PATH == _SCRIPT.parents[1] / review_file.name
    monkeypatch.setattr(stage_theme_audio, '_REVIEW_URLS_PATH', review_file)
    monkeypatch.chdir(working_directory)
    staging_dir = tmp_path / 'staging'
    downloads = []
    video = {
        'duration': 2,
        'formats': [encoded_audio['format']],
    }
    seen = mock_download(monkeypatch, video, encoded_audio['payload'])
    extract_info = stage_theme_audio.yt_dlp.YoutubeDL.extract_info

    def extract(self, **kwargs):
        downloads.append(kwargs['url'])
        return extract_info(self, **kwargs)

    monkeypatch.setattr(stage_theme_audio.yt_dlp.YoutubeDL, 'extract_info', extract)
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '--staging-dir',
        str(staging_dir),
        '--no-prefer-mp4a',
    ])

    stage_theme_audio.main()

    extension = encoded_audio['format']['ext']
    destinations = [
        staging_dir / f'{_BASENAME}.{extension}',
        staging_dir / f'456-abcdefghijk.{extension}',
        staging_dir / f'789-123456789_-.{extension}',
    ]
    assert downloads == [
        _URL,
        other_url,
    ]
    assert capsys.readouterr().out.splitlines() == [str(path) for path in destinations]
    assert set(staging_dir.iterdir()) == set(destinations)
    for destination in destinations:
        assert destination.read_bytes() == encoded_audio['payload']
    assert not seen['path'].parent.exists()


@pytest.mark.parametrize('contents', [
    'invalid JSON',
    '[]',
    '{}',
    'null',
    json.dumps({'https://www.youtube.com/watch?v=../../file': [123]}),
    json.dumps({_URL: 123}),
    json.dumps({_URL: []}),
    json.dumps({_URL: [0]}),
    json.dumps({_URL: [-1]}),
    json.dumps({_URL: [True]}),
    json.dumps({_URL: ['123']}),
    json.dumps({_URL: [1.5]}),
    json.dumps({_URL: [None]}),
    json.dumps({
        _URL: [123],
        'https://www.youtube.com/watch?v=123456789_-': [False],
    }),
])
def test_cli_validates_entire_review_file_before_downloading(monkeypatch, tmp_path, capsys, contents):
    review_file = tmp_path / 'theme-review-urls.json'
    review_file.write_text(contents, encoding='utf-8')
    monkeypatch.setattr(stage_theme_audio, '_REVIEW_URLS_PATH', review_file)
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '--staging-dir',
        str(tmp_path / 'staging'),
    ])

    def unexpected_download(*args):
        pytest.fail('Invalid review input must be rejected before downloading')

    monkeypatch.setattr(stage_theme_audio, '_download_audio', unexpected_download)

    with pytest.raises(SystemExit) as error:
        stage_theme_audio.main()

    assert error.value.code == 2
    assert capsys.readouterr().out == ''
    assert not (tmp_path / 'staging').exists()


def test_cli_requires_arguments_when_review_file_is_missing(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(stage_theme_audio, '_REVIEW_URLS_PATH', tmp_path / 'theme-review-urls.json')
    monkeypatch.setattr(sys, 'argv', ['stage_theme_audio.py'])

    with pytest.raises(SystemExit) as error:
        stage_theme_audio.main()

    assert error.value.code == 2
    assert 'theme-review-urls.json' in capsys.readouterr().err


def test_cli_requires_both_explicit_arguments_even_with_review_file(monkeypatch, tmp_path, capsys):
    review_file = tmp_path / 'theme-review-urls.json'
    review_file.write_text(json.dumps({_URL: [123]}), encoding='utf-8')
    monkeypatch.setattr(stage_theme_audio, '_REVIEW_URLS_PATH', review_file)
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '123',
    ])

    with pytest.raises(SystemExit) as error:
        stage_theme_audio.main()

    assert error.value.code == 2
    assert 'must be provided together' in capsys.readouterr().err


def test_cli_explicit_arguments_ignore_review_file(monkeypatch, tmp_path, capsys):
    review_file = tmp_path / 'theme-review-urls.json'
    review_file.write_text('invalid JSON', encoding='utf-8')
    monkeypatch.setattr(stage_theme_audio, '_REVIEW_URLS_PATH', review_file)
    monkeypatch.chdir(tmp_path)
    source = tmp_path / 'source.m4a'
    source.write_bytes(b'local audio')
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '123',
        _URL,
        str(source),
        '--staging-dir',
        str(tmp_path / 'staging'),
    ])

    stage_theme_audio.main()

    destination = tmp_path / 'staging' / f'{_BASENAME}.m4a'
    assert capsys.readouterr().out.strip() == str(destination)
    assert destination.read_bytes() == source.read_bytes()


def test_cli_batch_copies_refuse_to_overwrite(monkeypatch, tmp_path, capsys, encoded_audio):
    review_file = tmp_path / 'theme-review-urls.json'
    review_file.write_text(json.dumps({_URL: [
        123,
        456,
    ]}), encoding='utf-8')
    monkeypatch.setattr(stage_theme_audio, '_REVIEW_URLS_PATH', review_file)
    staging_dir = tmp_path / 'staging'
    staging_dir.mkdir()
    extension = encoded_audio['format']['ext']
    existing = staging_dir / f'456-abcdefghijk.{extension}'
    existing.write_bytes(b'previous review')
    mock_download(monkeypatch, {
        'duration': 2,
        'formats': [encoded_audio['format']],
    }, encoded_audio['payload'])
    monkeypatch.setattr(sys, 'argv', [
        'stage_theme_audio.py',
        '--staging-dir',
        str(staging_dir),
    ])

    with pytest.raises(SystemExit) as error:
        stage_theme_audio.main()

    assert error.value.code == 1
    first_destination = staging_dir / f'{_BASENAME}.{extension}'
    assert capsys.readouterr().out.strip() == str(first_destination)
    assert first_destination.read_bytes() == encoded_audio['payload']
    assert existing.read_bytes() == b'previous review'
    assert list(staging_dir.glob('.theme-audio-*')) == []
