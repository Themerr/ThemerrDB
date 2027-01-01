"""Stage audio from a ThemerrDB theme URL or an existing local audio file."""

# standard imports
import argparse
import math
import os
from pathlib import Path
import re
import shutil
import tempfile

# lib imports
import av
import yt_dlp


_AUDIO_EXTENSIONS = {
    'm4a': '.m4a',
    'webm': '.webm',
    'opus': '.opus',
    'ogg': '.ogg',
}
_AUDIO_CODECS = {
    'mp4a': 'aac',
    'opus': 'opus',
}


def _select_audio(video: dict, prefer_mp4a: bool) -> dict:
    """Match Themerr's largest supported stream and default AAC preference."""
    selected = {}
    for fmt in video.get('formats', []):
        if fmt.get('vcodec') != 'none' and 'audio only' not in fmt.get('format', ''):
            continue
        codec = (fmt.get('acodec') or '').split('.')[0]
        if codec not in _AUDIO_CODECS or not fmt.get('url'):
            continue
        size = fmt.get('filesize') or fmt.get('filesize_approx') or fmt.get('abr') or 0
        if codec not in selected or size > selected[codec][0]:
            selected[codec] = (
                size,
                fmt,
            )

    if prefer_mp4a and 'mp4a' in selected:
        return selected['mp4a'][1]
    if selected:
        return max(selected.values(), key=lambda value: value[0])[1]
    raise ValueError('No supported audio stream found')


def _validate_audio(path: Path, expected_duration: float, codec: str) -> None:
    """Decode the complete file using the same checks and tolerance as Themerr."""
    with av.open(str(path)) as container:
        if len(container.streams.audio) != 1 or container.streams.video:
            raise ValueError('Downloaded theme must contain only one audio stream')
        stream = container.streams.audio[0]
        if stream.codec_context.name != _AUDIO_CODECS[codec]:
            raise ValueError('Downloaded theme codec does not match the selected audio')
        stream.codec_context.options = {'err_detect': 'explode'}
        duration = sum(frame.samples / frame.sample_rate for frame in container.decode(stream))
    if duration <= 0 or abs(duration - expected_duration) > 1.0:
        raise ValueError(f'Incomplete theme audio: decoded {duration:.2f}s; expected {expected_duration:.2f}s')


def _copy_audio(source: Path, destination: Path, *, source_directory: Path) -> None:
    """Copy audio within a trusted source directory without replacing staged files."""
    root = source_directory.resolve(strict=True)
    source = source.resolve(strict=True)
    if not source.is_relative_to(root):
        raise ValueError('Audio source must be inside its permitted directory')
    if not source.is_file():
        raise ValueError('Audio source must be a regular file')
    with source.open('rb') as incoming:
        destination.parent.mkdir(parents=True, exist_ok=True)
        output = destination.open('xb')
        try:
            with output:
                shutil.copyfileobj(incoming, output)
        except BaseException:
            destination.unlink(missing_ok=True)
            raise


def _download_audio(url: str, staging_dir: Path, basename: str, prefer_mp4a: bool) -> Path:
    """Stage a complete native AAC or Opus download without transcoding."""
    params = {
        'format': 'bestaudio',
        'noplaylist': True,
        'socket_timeout': 10,
        'youtube_include_dash_manifest': False,
        'skip_unavailable_fragments': False,
        'retries': 3,
        'fragment_retries': 3,
        'fixup': 'never',
        'quiet': True,
        'noprogress': True,
        'logtostderr': True,
    }
    for name in (
        'deno',
        'node',
    ):
        runtime = shutil.which(name)
        if runtime:
            params['js_runtimes'] = {name: {'path': runtime}}
            break

    staging_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.theme-audio-', dir=staging_dir) as directory:
        with yt_dlp.YoutubeDL(params=params) as ydl:
            video = ydl.extract_info(url=url, download=False)
            if video and 'entries' in video:
                video = next((entry for entry in video['entries'] if entry), None)
            if not video:
                raise ValueError('No video found')
            duration = video.get('duration')
            if video.get('is_live') or not duration or not math.isfinite(duration) or duration <= 0:
                raise ValueError('Unable to verify theme audio: source duration is missing or video is live')
            fmt = _select_audio(video, prefer_mp4a)
            extension = _AUDIO_EXTENSIONS.get(fmt.get('ext'))
            if extension is None:
                raise ValueError('Unsupported audio container')
            destination = staging_dir / f'{basename}{extension}'
            if destination.exists():
                raise FileExistsError(f'Staged audio already exists: {destination}')
            path = Path(directory) / f'theme{extension}'
            info = {
                **video,
                **fmt,
            }
            ydl.params['outtmpl'] = {'default': str(path)}
            ydl.process_info(info)

        size = path.stat().st_size
        if not size:
            raise ValueError('Theme audio download did not produce a complete file')
        if fmt.get('filesize') and size != fmt['filesize']:
            raise ValueError('Incomplete theme audio: download size does not match the source')
        _validate_audio(path, duration, fmt['acodec'].split('.')[0])
        _copy_audio(path, destination, source_directory=Path(directory))
    return destination


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('issue_number', type=int, help='GitHub issue number')
    parser.add_argument('theme_url', help='canonical YouTube URL from the bot comment')
    parser.add_argument(
        'audio_file',
        nargs='?',
        type=Path,
        help='stage a local audio file within the working directory instead of downloading',
    )
    parser.add_argument('--staging-dir', type=Path, help='override the output directory')
    parser.add_argument(
        '--prefer-mp4a',
        action=argparse.BooleanOptionalAction,
        default=True,
        help="prefer AAC when available, matching Themerr's default (default: enabled)",
    )
    args = parser.parse_args()

    if args.issue_number < 1:
        parser.error('issue_number must be positive')
    match = re.fullmatch(r'https://www\.youtube\.com/watch\?v=([A-Za-z0-9_-]{11})', args.theme_url)
    if match is None:
        parser.error('theme_url must be a canonical YouTube watch URL')
    if args.audio_file is not None and not args.audio_file.suffix:
        parser.error('audio_file must have a file extension')

    staging_dir = args.staging_dir
    if staging_dir is None:
        documents = Path(os.environ.get('DOCUMENTS') or Path.home() / 'Documents')
        staging_dir = documents / 'Codex' / 'ThemerrDB' / 'theme-review-audio'
    staging_dir = staging_dir.expanduser().resolve()
    basename = f'{args.issue_number}-{match.group(1)}'

    try:
        if args.audio_file is None:
            destination = _download_audio(args.theme_url, staging_dir, basename, args.prefer_mp4a)
        else:
            destination = staging_dir / f'{basename}{args.audio_file.suffix}'
            _copy_audio(args.audio_file, destination, source_directory=Path.cwd())
    except (
        yt_dlp.utils.DownloadError,
        av.FFmpegError,
        OSError,
        ValueError,
        TypeError,
    ) as error:
        parser.exit(1, f'{error}\n')

    print(destination)


if __name__ == '__main__':
    main()
