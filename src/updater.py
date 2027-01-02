# standard imports
import argparse
import base64
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import IntEnum
import gzip
from html import escape
from io import BytesIO
from itertools import accumulate
import json
from math import ceil, floor
from operator import itemgetter
import os
from pathlib import Path
from queue import Queue
import re
from statistics import mean
import sys
import threading
import time
from typing import Callable, Optional
from threading import Lock
from urllib.parse import quote
import zlib

# lib imports
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from igdb.wrapper import IGDBWrapper
from iso3166 import countries_by_alpha2, countries_by_numeric
import isodate
import requests
import matplotlib
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.axes import Axes
from matplotlib.figure import Figure
from matplotlib.patches import FancyBboxPatch
from matplotlib.ticker import MaxNLocator, StrMethodFormatter

# load env
from dotenv import load_dotenv
load_dotenv()

# setup matplotlib
matplotlib.use('Agg')

# args placeholder
args = None

# databases
databases = {
    'game': {
        'all_items': [],
        'path': os.path.join('database', 'games', 'igdb'),
        'title': 'Games',
        'type': 'game',
        'api_endpoint': 'games',
        'api_fields': [
            'cover.url',
            'name',
            'release_dates.y',
            'slug',
            'summary',
            'url'
        ]
    },
    'game_collection': {
        'all_items': [],
        'path': os.path.join('database', 'game_collections', 'igdb'),
        'title': 'Game Collections',
        'type': 'game_collection',
        'api_endpoint': 'collections',
        'api_fields': [
            'name',
            'slug',
            'url'
        ]
    },
    'game_franchise': {
        'all_items': [],
        'path': os.path.join('database', 'game_franchises', 'igdb'),
        'title': 'Game Franchises',
        'type': 'game_franchise',
        'api_endpoint': 'franchises',
        'api_fields': [
            'name',
            'slug',
            'url'
        ]
    },
    'movie': {
        'all_items': [],
        'path': os.path.join('database', 'movies', 'themoviedb'),
        'title': 'Movies',
        'type': 'movie',
        'api_endpoint': 'movie',
    },
    'movie_collection': {
        'all_items': [],
        'path': os.path.join('database', 'movie_collections', 'themoviedb'),
        'title': 'Movie Collections',
        'type': 'movie_collection',
        'api_endpoint': 'collection',
    },
    'tv_show': {
        'all_items': [],
        'path': os.path.join('database', 'tv_shows', 'themoviedb'),
        'title': 'TV Shows',
        'type': 'tv_show',
        'api_endpoint': 'tv',
    },
}
imdb_path = os.path.join('database', 'movies', 'imdb')
TMDB_ID_EXPORTS = {
    'movie': ('movie_ids', 'adult_movie_ids'),
    'movie_collection': ('collection_ids',),
    'tv_show': ('tv_series_ids', 'adult_tv_series_ids'),
}

AVATAR_SIZE = 96
TOP_CONTRIBUTORS_LIMIT = 5
TOP_CONTRIBUTORS_CATEGORY_LIMIT = 3
TOP_CONTRIBUTORS_BASENAME = 'top_contributors'
TOP_CONTRIBUTORS_FILENAME = f'{TOP_CONTRIBUTORS_BASENAME}.svg'
JSON_EXTENSION = '.json'
PNG_CONTENT_TYPE = 'image/png'
DATABASE_ITEM_ID_PATTERN = re.compile(r'\d+')
IMDB_ID_PATTERN = re.compile(r'tt\d+')
REQUEST_THEME_LABEL = 'request-theme'
APPROVE_THEME_LABEL = 'approve-theme'
MIN_THEME_DURATION_SECONDS = 15
MAX_THEME_DURATION_SECONDS = 600
MAX_INLINE_YOUTUBE_REGION_CODES = 8
YOUTUBE_AVAILABILITY_FIELD = 'youtube_theme_availability'
YOUTUBE_AVAILABILITY_BATCH_SIZE = 50
YOUTUBE_AVAILABILITY_REFRESH_DAYS = 7
ISO_REGION_CODES = frozenset(countries_by_alpha2)
ANIME_GENRE_ID = 16
ANIME_LANGUAGE_CODES = {'ja', 'zh'}
ANIME_COUNTRY_CODES = {'CN', 'JP'}
ISSUE_UPDATE_FILES = {
    'anime': 'anime',
    'auto_close': 'auto_close.md',
    'comment': 'comment.md',
    'duplicate': 'duplicate.md',
    'exceptions': 'exceptions.md',
    'labels': 'issue-labels.json',
    'submission': 'submission.json',
    'title': 'title.md',
}
IGDB_ISSUE_GAME_FIELDS = ('involved_companies.company.country', 'involved_companies.developer', 'total_rating')
ISSUE_AUTHOR_BADGE_STYLE = 'for-the-badge'
ISSUE_AUTHOR_BADGES = {
    'contributions': {
        'label': 'contributions',
        'query_filters': ('is:closed', f'label:{APPROVE_THEME_LABEL}'),
    },
    'rejections': {
        'label': 'rejections',
        'query_filters': ('is:closed', 'reason:not-planned'),
        'color': 'red',
    },
    'open_requests': {
        'label': 'open requests',
        'query_filters': ('is:open', 'is:issue', f'label:{REQUEST_THEME_LABEL}'),
        'color': 'blue',
    },
}
DEFAULT_GITHUB_REPOSITORY = 'Themerr/ThemerrDB'
REPLACEMENT_REQUEST_OPTION = 'This is a replacement request. If checked, please provide a reason below.'
SAME_YOUTUBE_URL_CLOSE_MESSAGE = 'The YouTube url provided is the same as the current one.'
DUPLICATE_NO_REPLACEMENT_REASON_CLOSE_MESSAGE = (
    'This is a duplicate submission and no replacement reason was provided. '
    'Please check the [database](https://themerr.lizardbyte.dev/ThemerrDB) before submitting themes.'
)
CHART_WIDTH = 900
CONTRIBUTOR_IMAGE_MARGIN = 24
CONTRIBUTOR_CARD_GAP = 16
CONTRIBUTOR_SECTION_HEADER_HEIGHT = 40
CONTRIBUTOR_ROW_HEIGHT = 32
CHART_BACKGROUND = '#101827'
CHART_PANEL = '#172235'
CHART_LINE = '#2e405b'
CHART_TEXT = '#f2f6ff'
CHART_MUTED = '#aabbd2'
CONTRIBUTOR_ACCENT = '#65e5d0'
REQUEST_ACCENT = '#ffc785'
GROWTH_CHART_COLORS = {
    'movie': '#65e5d0',
    'game': '#c4a0fb',
    'tv_show': '#90abea',
    'game_collection': '#f5a2ca',
    'movie_collection': '#70cbfb',
    'game_franchise': '#ffc785',
}
OPEN_REQUESTS_BASENAME = 'open_requests'
CHART_FONT = '-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif'
CONTRIBUTOR_CATEGORIES = (
    'movies',
    'tv_shows',
    'games',
    'movie_collections',
    'game_collections',
    'game_franchises',
)
CONTRIBUTOR_IMAGE_SECTIONS = (
    {
        'title': 'All',
        'categories': CONTRIBUTOR_CATEGORIES,
        'output': TOP_CONTRIBUTORS_FILENAME,
    },
    {
        'title': 'Movies',
        'categories': ('movies',),
        'output': os.path.join('movies', TOP_CONTRIBUTORS_FILENAME),
    },
    {
        'title': 'TV Shows',
        'categories': ('tv_shows',),
        'output': os.path.join('tv_shows', TOP_CONTRIBUTORS_FILENAME),
    },
    {
        'title': 'Games',
        'categories': ('games',),
        'output': os.path.join('games', TOP_CONTRIBUTORS_FILENAME),
    },
    {
        'title': 'Movie Collections',
        'categories': ('movie_collections',),
        'output': os.path.join('movie_collections', TOP_CONTRIBUTORS_FILENAME),
    },
    {
        'title': 'Game Collections',
        'categories': ('game_collections',),
        'output': os.path.join('game_collections', TOP_CONTRIBUTORS_FILENAME),
    },
    {
        'title': 'Game Franchises',
        'categories': ('game_franchises',),
        'output': os.path.join('game_franchises', TOP_CONTRIBUTORS_FILENAME),
    },
)
DEPRECATED_CONTRIBUTOR_IMAGE_OUTPUTS = tuple(
    os.path.join(category, TOP_CONTRIBUTORS_FILENAME)
    for category in CONTRIBUTOR_CATEGORIES
)
DATABASE_URL_PATTERNS = {
    'game': r'https://www\.igdb\.com/games/(.+)/*.*',
    'game_collection': r'https://www\.igdb\.com/collections/(.+)/*.*',
    'game_franchise': r'https://www\.igdb\.com/franchises/(.+)/*.*',
    'movie': r'https://(?:www\.)?themoviedb\.org/movie/(\d+)(?=[-/?#]|$)',
    'movie_collection': r'https://(?:www\.)?themoviedb\.org/collection/(\d+)(?=[-/?#]|$)',
    'tv_show': r'https://(?:www\.)?themoviedb\.org/tv/(\d+)(?=[-/?#]|$)',
}

# setup queue
queue = Queue()


@dataclass
class ContributorProfile:
    user_id: str
    login: str
    name: str
    avatar_url: str


@dataclass
class TopContributor:
    user_id: str
    count: int
    profile: ContributorProfile
    avatar_data_uri: Optional[str] = None
    count_detail: str | None = None


class RateLimiter:
    """Rate limiter to control API request frequency."""

    def __init__(self, max_requests_per_second: float):
        """
        Initialize rate limiter.

        Parameters
        ----------
        max_requests_per_second : float
            Maximum number of requests allowed per second.
        """
        self.max_requests_per_second = max_requests_per_second
        self.min_interval = 1.0 / max_requests_per_second
        self.last_request_time = 0
        self.lock = Lock()

    def wait(self):
        """Wait if necessary to maintain rate limit."""
        with self.lock:
            now = time.time()
            time_since_last = now - self.last_request_time
            if time_since_last < self.min_interval:
                time.sleep(self.min_interval - time_since_last)
            self.last_request_time = time.time()


# Rate limiters for different APIs
tmdb_limiter = RateLimiter(max_requests_per_second=40)  # TMDB allows 40 requests/second
igdb_limiter = RateLimiter(max_requests_per_second=4)   # IGDB allows 4 requests/second


def print_github_warning(message: str) -> None:
    """
    Print a warning message.

    Emits a GitHub Actions warning annotation when running in CI, otherwise prints a plain warning.

    Parameters
    ----------
    message : str
        The warning message to print.
    """
    if os.environ.get('GITHUB_ACTIONS'):
        print(f'::warning::{message}')
    else:
        print(f'WARNING: {message}')


def print_github_error(message: str) -> None:
    """
    Print an error message.

    Emits a GitHub Actions error annotation when running in CI, otherwise prints a plain error.

    Parameters
    ----------
    message : str
        The error message to print.
    """
    if os.environ.get('GITHUB_ACTIONS'):
        print(f'::error::{message}')
    else:
        print(f'ERROR: {message}')


def create_github_session() -> requests.Session:
    """
    Create a GitHub API session.

    Returns
    -------
    requests.Session
        Session configured with GitHub headers and an optional token.
    """
    session = requests.Session()
    session.headers.update({
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'ThemerrDB README chart generator',
    })

    token = os.environ.get('GITHUB_TOKEN')
    if token:
        session.headers.update({'Authorization': f'Bearer {token}'})

    return session


def get_contributor_total(contributor: dict) -> int:
    """
    Return the total number of added and edited items for a contributor.

    Parameters
    ----------
    contributor : dict
        Contributor metadata from a ``contributors.json`` file.

    Returns
    -------
    int
        Total added and edited item count.
    """
    if not isinstance(contributor, dict):
        return 0

    try:
        return max(
            int(contributor.get('items_added', 0)) +
            int(contributor.get('items_edited', 0)),
            0
        )
    except (TypeError, ValueError):
        return 0


def load_contributor_totals(database_root: str, categories: tuple) -> dict:
    """
    Load and aggregate contributor totals for one or more categories.

    Parameters
    ----------
    database_root : str
        Root directory containing category database folders.
    categories : tuple
        Category directory names to aggregate.

    Returns
    -------
    dict
        Mapping of GitHub user ID to total contribution count.
    """
    totals = defaultdict(int)

    for category in categories:
        contributors_file = os.path.join(database_root, category, 'contributors.json')
        if not os.path.exists(contributors_file):
            continue

        try:
            with open(contributors_file, 'r', encoding='utf-8') as contributor_f:
                contributor_data = json.load(contributor_f)
        except (OSError, json.JSONDecodeError) as exc:
            print_github_warning(f'Unable to read contributor data from {contributors_file}: {exc}')
            continue

        if not isinstance(contributor_data, dict):
            continue

        for user_id, contributor in contributor_data.items():
            count = get_contributor_total(contributor=contributor)
            if count:
                totals[str(user_id)] += count

    return dict(totals)


def resolve_contributor_profile(
        user_id: str,
        session: requests.Session,
        *,
        fallback_login: str | None = None,
) -> ContributorProfile:
    """
    Resolve a GitHub user ID to profile details.

    Parameters
    ----------
    user_id : str
        Numeric GitHub user ID stored in contributor metadata.
    session : requests.Session
        GitHub API session.
    fallback_login : str | None
        Last known login when the GitHub profile lookup is unavailable.

    Returns
    -------
    ContributorProfile
        Resolved profile data, or a fallback profile when lookup fails.
    """
    fallback = ContributorProfile(
        user_id=user_id,
        login=fallback_login or f'user-{user_id}',
        name=fallback_login or f'User {user_id}',
        avatar_url=f'https://avatars.githubusercontent.com/u/{user_id}?size={AVATAR_SIZE}',
    )

    if os.environ.get('CI_TEST'):
        fallback.avatar_url = ''
        return fallback

    try:
        response = session.get(f'https://api.github.com/user/{user_id}', timeout=15)
        response.raise_for_status()
        profile_data = response.json()
    except (requests.RequestException, ValueError) as exc:
        print_github_warning(f'Unable to resolve GitHub user {user_id}: {exc}')
        return fallback

    login = profile_data.get('login')
    if not login:
        return fallback

    return ContributorProfile(
        user_id=user_id,
        login=login,
        name=profile_data.get('name') or login,
        avatar_url=f'https://github.com/{login}.png?size={AVATAR_SIZE}',
    )


def fetch_avatar_data_uri(profile: ContributorProfile, session: requests.Session) -> Optional[str]:
    """
    Fetch a contributor avatar and return it as a data URI.

    Parameters
    ----------
    profile : ContributorProfile
        Contributor profile with an avatar URL.
    session : requests.Session
        HTTP session.

    Returns
    -------
    Optional[str]
        Data URI for the avatar image, or ``None`` when the avatar cannot be fetched.
    """
    if not profile.avatar_url:
        return None

    try:
        response = session.get(profile.avatar_url, headers={'Accept': PNG_CONTENT_TYPE}, timeout=15)
        response.raise_for_status()
    except requests.RequestException:
        return None

    content_type = response.headers.get('Content-Type', PNG_CONTENT_TYPE).split(';', 1)[0]
    if not content_type.startswith('image/'):
        content_type = PNG_CONTENT_TYPE

    avatar = base64.b64encode(response.content).decode('ascii')
    return f'data:{content_type};base64,{avatar}'


def truncate_text(value: str, max_length: int) -> str:
    """
    Truncate text for fixed-width SVG labels.

    Parameters
    ----------
    value : str
        Text value to truncate.
    max_length : int
        Maximum text length.

    Returns
    -------
    str
        Truncated text.
    """
    if len(value) <= max_length:
        return value

    return f'{value[:max_length - 3]}...'


def append_contributor_avatar(
        parts: list,
        contributor: TopContributor,
        clip_id: str,
        avatar_x: int,
        avatar_y: int,
) -> None:
    """
    Append a compact contributor avatar to SVG parts.

    Parameters
    ----------
    parts : list
        SVG markup parts to append to.
    contributor : TopContributor
        Contributor to render.
    clip_id : str
        Unique clip path ID.
    avatar_x : int
        Avatar x position.
    avatar_y : int
        Avatar y position.
    """
    avatar_size = 24
    avatar_radius = avatar_size / 2
    center_x = avatar_x + avatar_radius
    center_y = avatar_y + avatar_radius

    if contributor.avatar_data_uri:
        avatar_uri = contributor.avatar_data_uri
        parts.extend([
            f'<clipPath id="{clip_id}"><circle cx="{center_x}" cy="{center_y}" r="{avatar_radius}"/></clipPath>',
            f'<image href="{avatar_uri}" x="{avatar_x}" y="{avatar_y}" '
            f'width="{avatar_size}" height="{avatar_size}" clip-path="url(#{clip_id})" '
            'preserveAspectRatio="xMidYMid slice"/>',
        ])
    else:
        initial = escape((contributor.profile.name or contributor.profile.login or '?')[:1].upper())
        parts.extend([
            f'<circle cx="{center_x}" cy="{center_y}" r="{avatar_radius}" fill="#404040" fill-opacity="0.5"/>',
            f'<text class="placeholder" x="{center_x}" y="{center_y + 4}" text-anchor="middle">{initial}</text>',
        ])


def append_contributor_card(
        parts: list,
        section: dict,
        x: int,
        y: int,
        width: int,
        height: int,
        display_limit: int,
        card_index: int,
        header_height: int = CONTRIBUTOR_SECTION_HEADER_HEIGHT,
        empty_label: str = 'No contributors yet',
) -> None:
    """
    Append one compact contributor card to SVG parts.

    Parameters
    ----------
    parts : list
        SVG markup parts to append to.
    section : dict
        Contributor section metadata and resolved contributors.
    x : int
        Card x position.
    y : int
        Card y position.
    width : int
        Card width.
    height : int
        Card height.
    display_limit : int
        Maximum contributors to show in the card.
    card_index : int
        Unique card index.
    header_height : int
        Space above the first row, including the title when present.
    empty_label : str
        Message displayed when the section has no ranked users.
    """
    visible_contributors = section['contributors'][:display_limit]
    title = section.get('title')
    name_max_length = 48 if width > 600 else 25
    login_max_length = 54 if width > 600 else 29
    count_x = x + width - 18

    parts.append(f'<rect class="card" x="{x}" y="{y}" width="{width}" height="{height}" rx="8"/>')
    if title:
        parts.append(f'<text class="section-title" x="{x + 16}" y="{y + 26}">{escape(title)}</text>')

    if not visible_contributors:
        parts.append(
            f'<text class="section-meta" x="{x + (width / 2)}" y="{y + header_height + 52}" '
            f'text-anchor="middle">{escape(empty_label)}</text>'
        )
        return

    for index, contributor in enumerate(visible_contributors, start=1):
        row_y = y + header_height + ((index - 1) * CONTRIBUTOR_ROW_HEIGHT)
        rank_x = x + 16
        avatar_x = x + 42
        avatar_y = row_y + 4
        text_x = avatar_x + 34
        clip_id = f'avatar-{card_index}-{index}'
        display_name = escape(truncate_text(contributor.profile.name, name_max_length))
        login = escape(truncate_text(f'@{contributor.profile.login}', login_max_length))

        if title or index > 1:
            parts.append(f'<line class="row-line" x1="{x + 16}" x2="{x + width - 16}" y1="{row_y}" y2="{row_y}"/>')
        parts.append(f'<text class="rank" x="{rank_x}" y="{row_y + 20}">{index}</text>')
        append_contributor_avatar(
            parts=parts,
            contributor=contributor,
            clip_id=clip_id,
            avatar_x=avatar_x,
            avatar_y=avatar_y,
        )
        if width > 600:
            bar_width = 230
            bar_x = count_x - bar_width - 78
            bar_y = row_y + 13
            filled_width = bar_width * contributor.count / visible_contributors[0].count
            parts.extend([
                f'<rect class="track" x="{bar_x}" y="{bar_y}" width="{bar_width}" height="6" rx="3"/>',
                f'<rect class="bar" x="{bar_x}" y="{bar_y}" width="{filled_width:.2f}" height="6" rx="3"/>',
            ])
        count_y = row_y + (13 if contributor.count_detail else 21)
        parts.extend([
            f'<text class="name" x="{text_x}" y="{row_y + 13}">{display_name}</text>',
            f'<text class="login" x="{text_x}" y="{row_y + 27}">{login}</text>',
            f'<text class="count" x="{count_x}" y="{count_y}" text-anchor="end">{contributor.count:,}</text>',
        ])
        if contributor.count_detail:
            detail = escape(contributor.count_detail)
            parts.append(
                f'<text class="section-meta" x="{count_x}" y="{row_y + 27}" text-anchor="end">{detail}</text>'
            )


def render_top_contributor_svg(sections: list) -> str:
    """Render the contribution leaderboard."""
    return render_leaderboard_svg(
        sections,
        title='Contribution Leaderboard',
        description='Top ThemerrDB contributors across all database categories.',
        subtitle='Added and edited themes',
        overall_limit=TOP_CONTRIBUTORS_LIMIT,
    )


def render_leaderboard_svg(
        sections: list,
        *,
        title: str,
        description: str,
        subtitle: str,
        overall_limit: int,
        empty_label: str = 'No contributors yet',
) -> str:
    """Render the overall ranking and any category cards as an SVG."""
    overall_header_height = CONTRIBUTOR_SECTION_HEADER_HEIGHT if sections[0].get('title') else 16
    all_card_height = overall_header_height + (overall_limit * CONTRIBUTOR_ROW_HEIGHT) + 20
    category_card_height = CONTRIBUTOR_SECTION_HEADER_HEIGHT + (
        TOP_CONTRIBUTORS_CATEGORY_LIMIT * CONTRIBUTOR_ROW_HEIGHT
    ) + 20
    content_width = CHART_WIDTH - (CONTRIBUTOR_IMAGE_MARGIN * 2)
    category_width = int((content_width - CONTRIBUTOR_CARD_GAP) / 2)
    category_sections = sections[1:]
    category_rows = int((len(category_sections) + 1) / 2)
    category_grid_height = (
        (category_rows * category_card_height) +
        (max(category_rows - 1, 0) * CONTRIBUTOR_CARD_GAP)
    )
    height = (
        74 + all_card_height +
        (CONTRIBUTOR_CARD_GAP if category_rows else 0) +
        category_grid_height +
        CONTRIBUTOR_IMAGE_MARGIN
    )

    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{CHART_WIDTH}" height="{height}" '
        f'viewBox="0 0 {CHART_WIDTH} {height}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(title)}</title>',
        f'<desc id="desc">{escape(description)}</desc>',
        '<style>',
        f'text{{font-family:{CHART_FONT}}}',
        f'.title{{fill:{CHART_TEXT};font-size:27px;font-weight:700}}',
        f'.subtitle{{fill:{CHART_MUTED};font-size:14px}}',
        f'.card{{fill:{CHART_PANEL};stroke:{CHART_LINE}}}',
        f'.section-title{{fill:{CHART_TEXT};font-size:18px;font-weight:700}}',
        f'.section-meta{{fill:{CHART_MUTED};font-size:12px}}',
        f'.row-line{{stroke:{CHART_LINE}}}',
        f'.rank{{fill:{CHART_MUTED};font-size:12px;font-weight:700}}',
        f'.name{{fill:{CHART_TEXT};font-size:13px;font-weight:700}}',
        f'.login{{fill:{CHART_MUTED};font-size:11px}}',
        f'.count{{fill:{CONTRIBUTOR_ACCENT};font-size:14px;font-weight:700}}',
        f'.placeholder{{fill:{CHART_TEXT};font-size:12px;font-weight:700}}',
        f'.track{{fill:{CHART_LINE}}}',
        f'.bar{{fill:{CONTRIBUTOR_ACCENT}}}',
        '</style>',
        f'<rect width="100%" height="100%" rx="16" fill="{CHART_BACKGROUND}"/>',
        f'<text class="title" x="24" y="34">{escape(title)}</text>',
        f'<text class="subtitle" x="24" y="58">{escape(subtitle)}</text>',
    ]

    append_contributor_card(
        parts=parts,
        section=sections[0],
        x=CONTRIBUTOR_IMAGE_MARGIN,
        y=74,
        width=content_width,
        height=all_card_height,
        display_limit=overall_limit,
        card_index=0,
        header_height=overall_header_height,
        empty_label=empty_label,
    )

    category_start_y = 74 + all_card_height + CONTRIBUTOR_CARD_GAP
    for index, section in enumerate(category_sections, start=1):
        row = int((index - 1) / 2)
        column = (index - 1) % 2
        card_x = CONTRIBUTOR_IMAGE_MARGIN + (column * (category_width + CONTRIBUTOR_CARD_GAP))
        card_y = category_start_y + (row * (category_card_height + CONTRIBUTOR_CARD_GAP))
        append_contributor_card(
            parts=parts,
            section=section,
            x=card_x,
            y=card_y,
            width=category_width,
            height=category_card_height,
            display_limit=TOP_CONTRIBUTORS_CATEGORY_LIMIT,
            card_index=index,
        )

    parts.append('</svg>')
    return '\n'.join(parts) + '\n'


def render_top_contributor_json(title: str, categories: tuple, contributors: list) -> str:
    """
    Render top contributor data as JSON.

    Parameters
    ----------
    title : str
        Contributor section title.
    categories : tuple
        Category directory names included in the section.
    contributors : list
        Top contributors for the section.

    Returns
    -------
    str
        JSON markup.
    """
    contributor_data = {
        'title': title,
        'categories': list(categories),
        'contributors': [
            {
                'user_id': contributor.user_id,
                'login': contributor.profile.login,
                'name': contributor.profile.name,
                'avatar_url': contributor.profile.avatar_url,
                'contributions': contributor.count,
            }
            for contributor in contributors
        ],
    }

    return f'{json.dumps(obj=contributor_data, indent=2)}\n'


def remove_deprecated_top_contributor_images(database_root: str) -> None:
    """
    Remove category-specific contributor SVGs replaced by the combined leaderboard.

    Parameters
    ----------
    database_root : str
        Root directory containing category database folders.
    """
    for output in DEPRECATED_CONTRIBUTOR_IMAGE_OUTPUTS:
        output_file = os.path.join(database_root, output)
        if os.path.exists(output_file):
            os.remove(output_file)


def build_top_contributor_images(
        database_root: str = 'database',
        profile_resolver: Optional[Callable[[str], ContributorProfile]] = None,
        session: Optional[requests.Session] = None
) -> None:
    """
    Build the top contributor leaderboard SVG and section JSON files.

    Parameters
    ----------
    database_root : str
        Root directory containing category database folders.
    profile_resolver : Optional[Callable[[str], ContributorProfile]]
        Optional profile resolver for tests.
    session : Optional[requests.Session]
        Optional HTTP session for GitHub requests.
    """
    session = session or create_github_session()
    profile_cache = {}
    avatar_cache = {}

    if profile_resolver is None:
        def profile_resolver(user_id: str) -> ContributorProfile:
            return resolve_contributor_profile(user_id=user_id, session=session)

    sections = []
    for section in CONTRIBUTOR_IMAGE_SECTIONS:
        totals = load_contributor_totals(database_root=database_root, categories=section['categories'])
        top_contributors = sorted(
            totals.items(),
            key=lambda item: (-item[1], item[0])
        )[:TOP_CONTRIBUTORS_LIMIT]
        contributors = []

        for user_id, count in top_contributors:
            if user_id not in profile_cache:
                profile_cache[user_id] = profile_resolver(user_id)

            profile = profile_cache[user_id]
            if profile.avatar_url not in avatar_cache:
                avatar_cache[profile.avatar_url] = fetch_avatar_data_uri(profile=profile, session=session)

            contributors.append(TopContributor(
                user_id=user_id,
                count=count,
                profile=profile,
                avatar_data_uri=avatar_cache[profile.avatar_url],
            ))

        sections.append({
            'title': section['title'],
            'categories': section['categories'],
            'contributors': contributors,
        })

        output_file = os.path.join(database_root, section['output'])
        os.makedirs(os.path.dirname(output_file), exist_ok=True)

        contributor_json = render_top_contributor_json(
            title=section['title'],
            categories=section['categories'],
            contributors=contributors,
        )
        json_file = os.path.splitext(output_file)[0] + JSON_EXTENSION
        with open(json_file, 'w', encoding='utf-8') as contributor_f:
            contributor_f.write(contributor_json)

    output_file = os.path.join(database_root, TOP_CONTRIBUTORS_FILENAME)
    os.makedirs(os.path.dirname(output_file), exist_ok=True)

    svg = render_top_contributor_svg(sections=sections)
    with open(output_file, 'w', encoding='utf-8') as contributor_f:
        contributor_f.write(svg)

    remove_deprecated_top_contributor_images(database_root=database_root)


def _load_open_request_counts(repository: str, session: requests.Session) -> list[tuple[str | None, int]]:
    """Count open theme issues by author, following every page of GitHub results."""
    url = f'https://api.github.com/repos/{repository}/issues'
    params = {'state': 'open', 'labels': REQUEST_THEME_LABEL, 'per_page': 100, 'direction': 'asc'}
    authors_by_issue = {}
    while url:
        response = session.get(url, params=params, timeout=15)
        response.raise_for_status()
        authors_by_issue.update(
            (issue['number'], (issue.get('user') or {}).get('login'))
            for issue in response.json()
            if 'pull_request' not in issue
        )
        url = response.links.get('next', {}).get('url')
        params = None

    counts = Counter(authors_by_issue.values())
    return sorted(counts.items(), key=lambda item: (-item[1], (item[0] or '').casefold()))


def _render_open_requests_svg(counts: list[tuple[str | None, int]], summary: str) -> str:
    """Render every open request count in a chart for the README."""
    columns = 2 if len(counts) > 10 else 1
    rows = max(1, (len(counts) + columns - 1) // columns)
    row_height = 34
    height = 105 + row_height * rows
    margin = 24
    gap = 16
    panel_width = (CHART_WIDTH - 2 * margin - gap * (columns - 1)) // columns
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-labelledby="title desc" '
        f'width="{CHART_WIDTH}" height="{height}" viewBox="0 0 {CHART_WIDTH} {height}">',
        '<title id="title">Open Theme Requests by Submitter</title>',
        f'<desc id="desc">{summary}. All submitters with open theme requests, ordered by request count.</desc>',
        '<style>',
        f'text{{font-family:{CHART_FONT};fill:{CHART_TEXT}}}',
        f'.muted{{fill:{CHART_MUTED};font-size:14px}}',
        f'.count{{fill:{REQUEST_ACCENT};font-size:15px;font-weight:700}}',
        '</style>',
        f'<rect width="100%" height="100%" rx="16" fill="{CHART_BACKGROUND}"/>',
        '<text x="24" y="36" font-size="27" font-weight="700">Open Theme Requests by Submitter</text>',
        f'<text class="muted" x="24" y="60">{summary}</text>',
    ]
    for column in range(columns):
        x = margin + column * (panel_width + gap)
        parts.append(
            f'<rect x="{x}" y="77" width="{panel_width}" height="{height - 101}" rx="10" fill="{CHART_PANEL}"/>'
        )
    if not counts:
        parts.append('<text class="muted" x="42" y="100">No open theme requests</text>')

    for index, (login, count) in enumerate(counts):
        label = f'@{escape(login)}' if login else 'Unknown author'
        column, row = divmod(index, rows)
        left = margin + column * (panel_width + gap) + 18
        bar_width = panel_width - 36
        right = left + bar_width
        y = 99 + row_height * row
        filled_width = bar_width * count / counts[0][1]
        parts.extend([
            f'<text x="{left}" y="{y}" font-size="14">{label}</text>',
            f'<text class="count" x="{right}" y="{y}" text-anchor="end">{count:,}</text>',
            f'<rect x="{left}" y="{y + 5}" width="{bar_width}" height="4" rx="2" fill="{CHART_LINE}"/>',
            f'<rect x="{left}" y="{y + 5}" width="{filled_width:.2f}" height="4" rx="2" fill="{REQUEST_ACCENT}"/>',
        ])

    parts.append('</svg>')
    return '\n'.join(parts) + '\n'


def _render_open_requests_page(repository: str, counts: list[tuple[str | None, int]], summary: str) -> str:
    """Render a Pages table with every author's count and a link to their open issues."""
    issues_url = f'https://github.com/{repository}/issues'
    issue_filter = f'is:issue is:open label:{REQUEST_THEME_LABEL}'
    lines = [
        '---',
        'layout: page',
        'title: Open Theme Requests by Submitter',
        'permalink: /open_requests.html',
        '---',
        '',
        summary,
        '',
        f'[View all open theme requests on GitHub]({issues_url}?q={quote(issue_filter)})',
        '',
    ]
    if not counts:
        lines.append('No open theme requests.')
    else:
        lines.extend(['| Submitter | Open requests |', '| --- | ---: |'])
        for login, count in counts:
            query = quote(f'{issue_filter} author:{login}')
            author = f'<a href="{issues_url}?q={query}">@{escape(login)}</a>' if login else 'Unknown author'
            lines.append(f'| {author} | {count:,} |')

    return '\n'.join(lines) + '\n'


def _write_open_request_outputs(database_root: str = 'database') -> None:
    """Publish a complete request snapshot, retaining the previous one if the fetch fails."""
    repository = os.environ.get('GITHUB_REPOSITORY', DEFAULT_GITHUB_REPOSITORY)
    try:
        with create_github_session() as session:
            counts = _load_open_request_counts(repository=repository, session=session)
    except requests.RequestException as exc:
        print_github_warning(f'Unable to refresh open theme request counts: {exc}')
        return

    total = sum(count for _, count in counts)
    summary = f'{total:,} open · Updated {datetime.now(timezone.utc):%Y-%m-%d} UTC'
    svg = _render_open_requests_svg(counts=counts, summary=summary)
    page = _render_open_requests_page(repository=repository, counts=counts, summary=summary)

    os.makedirs(database_root, exist_ok=True)
    with open(os.path.join(database_root, f'{OPEN_REQUESTS_BASENAME}.svg'), 'w', encoding='utf-8') as chart_f:
        chart_f.write(svg)
    with open(os.path.join(database_root, f'{OPEN_REQUESTS_BASENAME}.md'), 'w', encoding='utf-8') as page_f:
        page_f.write(page)


def exception_writer(error: Exception, name: str, end_program: bool = False) -> None:
    print_github_error(f'Error processing {name}: {error}')

    files = [ISSUE_UPDATE_FILES['comment'], ISSUE_UPDATE_FILES['exceptions']]
    for file in files:
        with open(file, "a", encoding='utf-8') as f:
            f.write(f'# :bangbang: **Exception Occurred** :bangbang:\n\n```txt\n{error}\n```\n\n')

    if end_program:
        if not os.environ.get('CI_TEST'):
            # exit without error to allow the rest of GitHub workflow steps to run
            sys.exit(0)  # pragma: no cover
        else:
            raise error


def igdb_authorization(client_id: str, client_secret: str) -> dict:
    """
    Get the igdb authorization.

    Parameters
    ----------
    client_id : str
        Twitch developer client id.
    client_secret : str
        Twitch developer client secret.

    Returns
    -------
    dict
        Dictionary containing access token and expiration.
    """
    auth_headers = {
        'Accept': 'application/json',
        'client_id': client_id,
        'client_secret': client_secret,
        'grant_type': 'client_credentials'
    }

    token_url = 'https://id.twitch.tv/oauth2/token'

    authorization = requests.post(url=token_url, data=auth_headers).json()
    return authorization


wrapper = None


def get_igdb_wrapper() -> IGDBWrapper:
    global wrapper

    if wrapper is None:
        auth = igdb_authorization(
            client_id=os.getenv("TWITCH_CLIENT_ID"),
            client_secret=os.getenv("TWITCH_CLIENT_SECRET")
        )
        wrapper = IGDBWrapper(client_id=os.getenv("TWITCH_CLIENT_ID"), auth_token=auth.get('access_token'))

    return wrapper


def requests_loop(url: str,
                  headers: Optional[dict] = None,
                  method: Callable = requests.get,
                  max_tries: int = 3,
                  allow_statuses: list = [requests.codes.ok],
                  no_retry_statuses: list = []) -> requests.Response:
    count = 1
    response = None
    while count <= max_tries:
        print(f'Processing {url} ... (attempt {count} of {max_tries})')
        try:
            tmdb_limiter.wait()  # Apply TMDB rate limiting
            response = method(url=url, headers=headers)
        except (requests.exceptions.RequestException, Exception) as e:
            print_github_error(f'Error processing {url} - {e}')
        else:
            if response.status_code in allow_statuses:
                return response
            elif response.status_code in no_retry_statuses:
                print_github_error(f'Permanent error for {url} - {response.status_code}, not retrying')
                return response
            else:
                print_github_warning(f'Error processing {url} - {response.status_code}')

        time.sleep(2**count)
        count += 1

    return response


def process_queue() -> None:
    """
    Add items to the queue.
    This is an endless loop to add items to the queue.
    Examples
    --------
    >>> threads = threading.Thread(target=process_queue, daemon=True)
    ...
    """
    while True:
        item = queue.get()
        try:
            queue_handler(item=item)  # process the item from the queue
        except BaseException as e:  # NOSONAR(S5754)
            # intentional broad catch: SystemExit (from sys.exit in exception_writer) is a BaseException, not Exception;
            # catching broadly here ensures queue.task_done() is always called and the thread stays alive
            print_github_error(f'Error processing queue item {item}: {e}')
        finally:
            queue.task_done()  # always mark the item done, even on failure


def queue_handler(item: tuple) -> None:
    data = process_item_id(item_type=item[0], item_id=item[1])
    if not data:
        return
    if item[0] == 'movie':
        databases[item[0]]['all_items'].append({
            'id': data['id'],
            'imdb_id': data.get('imdb_id'),  # imdb_id may not always be present
            'title': data['title']
        })
    else:
        databases[item[0]]['all_items'].append({
            'id': data['id'],
            'title': data['name']  # name is used in all cases except tmdb movies
        })


def start_queue_workers(worker_count: int = 40) -> None:
    """Start worker threads for processing queued database items."""
    for _ in range(worker_count):
        try:
            worker_thread = threading.Thread(target=process_queue)
            worker_thread.daemon = True
            worker_thread.start()
        except RuntimeError as r_e:
            print_github_error(f'RuntimeError encountered: {r_e}')
            break


start_queue_workers()


def _get_igdb_query_filter(item_id: int | str) -> tuple[str, int | str]:
    """Return the IGDB field and value used to query an item."""
    try:
        int(item_id)
    except ValueError:
        return 'slug', f'"{item_id}"'

    return 'id', item_id


def _load_igdb_item_data(item_type: str, item_id: int | str) -> tuple[str, int | str, dict]:
    """Load item metadata from IGDB."""
    database_path = databases[item_type]['path']
    where_type, where = _get_igdb_query_filter(item_id=item_id)

    print(f'Searching igdb for {where_type}: {where}')

    endpoint = databases[item_type]['api_endpoint']
    fields = databases[item_type]['api_fields']
    issue_update = getattr(args, 'issue_update', False)
    if issue_update:
        prefix = '' if item_type == 'game' else 'games.'
        fields = fields + [f'{prefix}{field}' for field in IGDB_ISSUE_GAME_FIELDS]

    igdb_limiter.wait()  # Apply IGDB rate limiting
    byte_array = get_igdb_wrapper().api_request(
        endpoint=endpoint,
        query=f'fields {", ".join(fields)}; where {where_type} = ({where}); limit 1; offset 0;'
    )
    json_result = json.loads(byte_array)

    try:
        json_data = json_result[0]
        item_id = json_data['id']
    except (KeyError, IndexError) as e:
        exception_writer(
            error=Exception(f'Error getting game id: {e}'),
            name='igdb',
            end_program=not issue_update,
        )
        return database_path, item_id, {}

    return database_path, item_id, json_data


def _create_tmdb_session() -> requests.Session:
    """Create a TMDB session with credentials kept out of request URLs.

    Returns
    -------
    requests.Session
        Session configured with the TMDB API key as a request parameter.
    """
    session = requests.Session()
    session.params.update({'api_key': os.environ["TMDB_API_KEY_V3"]})
    return session


def _load_tmdb_item_data(item_type: str, item_id: int | str) -> tuple[str, int | str, dict]:
    """Load item metadata from TMDB."""
    database_path = databases[item_type]['path']
    endpoint = databases[item_type]['api_endpoint']
    url = f'https://api.themoviedb.org/3/{endpoint}/{item_id}'
    response = requests_loop(url=url, method=_create_tmdb_session().get, no_retry_statuses=[404])

    status = response.status_code if response is not None else None
    if status == 200:
        return database_path, item_id, response.json()

    if getattr(args, 'daily_update', False):
        print_github_warning(f'TMDB details unavailable for {item_type} {item_id} ({status}); using stored metadata')
    elif status == 404:
        if getattr(args, 'issue_update', False):
            exception_writer(
                error=Exception(
                    f'Error processing TMDB url: {item_type} id {item_id} not found or unavailable',
                ),
                name='tmdb',
            )
    else:
        exception_writer(
            error=Exception(f'tmdb api returned a non 200 status code of: {status}'),
            name='tmdb',
            end_program=True,
        )

    return database_path, item_id, {}


def _load_item_data(item_type: str, item_id: int | str) -> tuple[str, int | str, dict]:
    """Load provider metadata for a database item."""
    if item_type.startswith('game'):
        return _load_igdb_item_data(item_type=item_type, item_id=item_id)

    return _load_tmdb_item_data(item_type=item_type, item_id=item_id)


def _load_existing_item_data(item_file: str) -> dict:
    """Load the existing database item and write duplicate metadata when needed."""
    if not os.path.isfile(item_file):
        return {}

    if args.issue_update:
        with open(ISSUE_UPDATE_FILES['duplicate'], "w") as duplicate_f:
            duplicate_f.write('This item already exists in the database.')

    with open(file=item_file, mode='r') as og_f:
        return json.load(fp=og_f)


def _build_issue_author_badge(badge_type: str,
                              author: Optional[str] = None,
                              repository: Optional[str] = None) -> str:
    """Build an author-scoped issue-count badge.

    Parameters
    ----------
    badge_type : str
        Badge config key from ISSUE_AUTHOR_BADGES.
    author : str, optional
        GitHub username to search for. Defaults to the issue author login.
    repository : str, optional
        GitHub repository in owner/name format. Defaults to the current repository.

    Returns
    -------
    str
        Markdown badge link, or an empty string when no author is available.
    """
    badge_config = ISSUE_AUTHOR_BADGES[badge_type]
    author = author or os.environ.get('ISSUE_AUTHOR_LOGIN', '')
    if not author:
        return ''

    repository = repository or os.environ.get('GITHUB_REPOSITORY', DEFAULT_GITHUB_REPOSITORY)
    label = badge_config['label']
    query = ' '.join([
        f'repo:{repository}',
        *badge_config['query_filters'],
        f'author:{author}',
    ])
    encoded_query = quote(query, safe='')
    badge_options = [
        f'query={encoded_query}',
        f'style={ISSUE_AUTHOR_BADGE_STYLE}',
        f'label={quote(label)}',
    ]
    if badge_config.get('color'):
        badge_options.append(f'color={badge_config["color"]}')

    badge_query = '&'.join(badge_options)
    badge_url = f'https://img.shields.io/github/issues-search?{badge_query}'
    issues_url = f'https://github.com/{repository}/issues?q={encoded_query}'
    return f'[![{label}]({badge_url})]({issues_url})'


def _build_issue_comment_badges(author: Optional[str] = None, repository: Optional[str] = None) -> str:
    """Build the leading issue comment badges for an author."""
    badges = [
        _build_issue_author_badge(
            badge_type=badge_type,
            author=author,
            repository=repository,
        )
        for badge_type in ISSUE_AUTHOR_BADGES
    ]
    return ' '.join(badge for badge in badges if badge)


def _write_issue_comment_header() -> None:
    """Write the leading issue comment content.

    Returns
    -------
    None
        The comment file is initialized only when author badges can be built.
    """
    badges = _build_issue_comment_badges()
    if not badges:
        return

    with open(ISSUE_UPDATE_FILES['comment'], "w", encoding='utf-8') as comment_f:
        comment_f.write(f'{badges}\n\n')


def _html_line_breaks(value: str) -> str:
    """Normalize issue-body line breaks for Markdown table output."""
    return value.replace('\n', '<br>').replace('\r', '<br>')


def _issue_metadata(title: str,
                    issue_title: str,
                    year: int | str = '',
                    poster: str = '',
                    summary: str = '') -> dict:
    """Create the common issue metadata payload."""
    return {
        'issue_title': issue_title,
        'poster': poster,
        'summary': summary,
        'title': title,
        'year': year,
    }


def _build_game_issue_metadata(json_data: dict) -> dict:
    """Build issue metadata for an IGDB game."""
    title = json_data['name']
    year = json_data['release_dates'][0]['y']
    poster = f"![poster](https:{json_data['cover']['url'].replace('/t_thumb/', '/t_cover_big/')})"
    summary = _html_line_breaks(value=json_data['summary'])
    return _issue_metadata(
        title=title,
        year=year,
        issue_title=f"[GAME]: {title} ({year})",
        poster=poster,
        summary=summary,
    )


def _build_movie_issue_metadata(json_data: dict) -> dict:
    """Build issue metadata for a TMDB movie."""
    title = json_data['title']
    year = json_data['release_date'].split('-')[0]
    poster = f"![poster](https://image.tmdb.org/t/p/w185{json_data['poster_path']})"
    summary = _html_line_breaks(value=json_data['overview'])
    return _issue_metadata(
        title=title,
        year=year,
        issue_title=f"[MOVIE]: {title} ({year})",
        poster=poster,
        summary=summary,
    )


def _build_tmdb_group_issue_metadata(json_data: dict, issue_prefix: str) -> dict:
    """Build issue metadata for a TMDB grouped item."""
    title = json_data['name']
    poster = f"![poster](https://image.tmdb.org/t/p/w185{json_data['poster_path']})"
    summary = _html_line_breaks(value=json_data['overview'])
    return _issue_metadata(
        title=title,
        issue_title=f"[{issue_prefix}]: {title}",
        poster=poster,
        summary=summary,
    )


def _build_tv_show_issue_metadata(json_data: dict) -> dict:
    """Build issue metadata for a TMDB TV show."""
    title = json_data['name']
    year = json_data['first_air_date'].split('-')[0]
    poster = f"![poster](https://image.tmdb.org/t/p/w185{json_data['poster_path']})"
    summary = _html_line_breaks(value=json_data['overview'])
    return _issue_metadata(
        title=title,
        year=year,
        issue_title=f"[TV SHOW]: {title} ({year})",
        poster=poster,
        summary=summary,
    )


def _build_issue_metadata(item_type: str, json_data: dict) -> dict:
    """Build issue metadata for the submitted item type."""
    metadata_builders = {
        'game': _build_game_issue_metadata,
        'game_collection': lambda data: _issue_metadata(
            title=data['name'],
            issue_title=f"[GAME COLLECTION]: {data['name']}",
        ),
        'game_franchise': lambda data: _issue_metadata(
            title=data['name'],
            issue_title=f"[GAME FRANCHISE]: {data['name']}",
        ),
        'movie': _build_movie_issue_metadata,
        'movie_collection': lambda data: _build_tmdb_group_issue_metadata(
            json_data=data,
            issue_prefix='MOVIE COLLECTION',
        ),
        'tv_show': _build_tv_show_issue_metadata,
    }
    return metadata_builders[item_type](json_data)


def _string_values(value: object) -> set[str]:
    """Return string values from a scalar or list metadata field."""
    if isinstance(value, str):
        return {value}
    if isinstance(value, list):
        return {item for item in value if isinstance(item, str)}
    return set()


def _metadata_objects(value: object) -> list[dict]:
    """Return expanded metadata objects from a provider's list field."""
    if isinstance(value, list):
        return [entry for entry in value if isinstance(entry, dict)]
    return []


def _tmdb_production_country_codes(item: dict) -> set[str]:
    """Return TMDB's production country codes."""
    return {
        country['iso_3166_1']
        for country in _metadata_objects(item.get('production_countries'))
        if isinstance(country.get('iso_3166_1'), str)
    }


def _is_anime(item_type: str, json_data: dict) -> bool:
    """Return whether TMDB metadata identifies an animated Japanese or Chinese item."""
    if item_type not in {'movie', 'tv_show'}:
        return False

    genres = json_data.get('genres', [])
    if not any(
            isinstance(genre, dict) and (
                genre.get('id') == ANIME_GENRE_ID or genre.get('name') == 'Animation'
            )
            for genre in genres
    ):
        return False

    language_codes = {
        code.lower()
        for code in (
            _string_values(json_data.get('original_language')) |
            _string_values(json_data.get('languages')) |
            {
                language.get('iso_639_1')
                for language in json_data.get('spoken_languages', [])
                if isinstance(language, dict) and isinstance(language.get('iso_639_1'), str)
            }
        )
    }
    country_codes = {
        code.upper()
        for code in (
            _string_values(json_data.get('origin_country')) |
            _tmdb_production_country_codes(json_data)
        )
    }

    return bool(ANIME_LANGUAGE_CODES & language_codes or ANIME_COUNTRY_CODES & country_codes)


def _write_anime_marker(item_type: str, json_data: dict) -> None:
    """Write the workflow marker used to apply the anime issue label."""
    if _is_anime(item_type=item_type, json_data=json_data):
        with open(ISSUE_UPDATE_FILES['anime'], 'w', encoding='utf-8') as anime_f:
            anime_f.write('true\n')


def _igdb_developer_country_codes(game: dict) -> set[str]:
    """Convert the countries of a game's developers to two-letter ISO codes."""
    countries = set()
    for involvement in _metadata_objects(game.get('involved_companies')):
        company = involvement.get('company')
        if involvement.get('developer') is True and isinstance(company, dict):
            country = countries_by_numeric.get(str(company.get('country')).zfill(3))
            if country:
                countries.add(country.alpha2)
    return countries


def _build_issue_labels(item_type: str, item: dict, title: str) -> list[str]:
    """Build labels from the generated title and the provider's available metadata."""
    labels = [f"type:{title.split(']', 1)[0][1:]}"]

    if item_type.startswith('game'):
        games = [item] if item_type == 'game' else _metadata_objects(item.get('games'))
        countries = {code for game in games for code in _igdb_developer_country_codes(game)}
        ratings = [game.get('total_rating') for game in games]
        scale = 10
    else:
        members = [item, *_metadata_objects(item.get('parts'))]
        countries = {
            code.upper()
            for member in members
            for code in (_string_values(member.get('origin_country')) or _tmdb_production_country_codes(member))
            if re.fullmatch(r'[a-zA-Z]{2}', code)
        }
        ratings = [member.get('vote_average') for member in members if member.get('vote_count') != 0]
        scale = 1

    labels.extend(f'country:{code}' for code in sorted(countries))
    scores = [rating / scale for rating in ratings if type(rating) in (int, float) and 0 <= rating <= 10 * scale]
    if scores:
        labels.append(f'rating:{floor(mean(scores) + 0.5)}')
    return labels


def _write_issue_metadata_files(item_type: str, json_data: dict, youtube_url: Optional[str]) -> None:
    """Write the issue comment, title, and labels for an issue update."""
    metadata = _build_issue_metadata(item_type=item_type, json_data=json_data)
    issue_comment = f"""
| Property | Value |
| --- | --- |
| title | {metadata['title']} |
| year | {metadata['year']} |
| summary | {metadata['summary']} |
| id | {json_data['id']} |
| youtube_theme_url | {youtube_url or ''} |
| poster | {metadata['poster']} |
"""
    with open(ISSUE_UPDATE_FILES['comment'], "a", encoding='utf-8') as comment_f:
        comment_f.write(issue_comment)

    with open(ISSUE_UPDATE_FILES['title'], "w") as title_f:
        title_f.write(metadata['issue_title'])

    with open(ISSUE_UPDATE_FILES['labels'], 'w', encoding='utf-8') as labels_file:
        json.dump(_build_issue_labels(item_type=item_type, item=json_data, title=metadata['issue_title']), labels_file)


def _has_replacement_request(issue_submission: Optional[dict]) -> bool:
    """Return whether a duplicate submission says it is replacing an existing theme."""
    if not issue_submission:
        return False

    replacement_reason = str(issue_submission.get('replacement_reason') or '').strip()
    if replacement_reason:
        return True

    additional_information = issue_submission.get('additional_information', [])
    if isinstance(additional_information, str):
        additional_information = [additional_information]

    return REPLACEMENT_REQUEST_OPTION in additional_information


def _write_auto_close_message(message: str) -> None:
    """Write the auto-close comment body for the workflow close step."""
    with open(ISSUE_UPDATE_FILES['auto_close'], "w") as auto_close_f:
        auto_close_f.write(message)


def _update_issue_audit_data(og_data: dict,
                             item_type: str,
                             youtube_url: Optional[str],
                             issue_submission: Optional[dict] = None,
                             *,
                             better_availability: bool = False) -> None:
    """Update contributor and timestamp fields for an issue update."""
    now = int(datetime.now(timezone.utc).timestamp())
    if 'youtube_theme_added' not in og_data:
        og_data['youtube_theme_added'] = now
    og_data['youtube_theme_edited'] = now

    original_submission = 'youtube_theme_added_by' not in og_data
    if original_submission:
        og_data['youtube_theme_added_by'] = os.environ['ISSUE_AUTHOR_USER_ID']
    og_data['youtube_theme_edited_by'] = os.environ['ISSUE_AUTHOR_USER_ID']

    update_contributor_info(original=original_submission, base_dir=databases[item_type]['path'])

    if youtube_url and og_data.get('youtube_theme_url') == youtube_url:
        _write_auto_close_message(message=SAME_YOUTUBE_URL_CLOSE_MESSAGE)
    elif not original_submission and not _has_replacement_request(issue_submission=issue_submission):
        if better_availability:
            with open(ISSUE_UPDATE_FILES['comment'], 'a', encoding='utf-8') as comment_file:
                comment_file.write(
                    '\nThe submitted video improves on the existing video\'s YouTube availability. '
                    'This replacement is open for review.\n'
                )
        else:
            _write_auto_close_message(message=DUPLICATE_NO_REPLACEMENT_REASON_CLOSE_MESSAGE)


def _apply_issue_update(item_type: str,
                        json_data: dict,
                        og_data: dict,
                        youtube_url: Optional[str],
                        issue_submission: Optional[dict],
                        *,
                        better_availability: bool) -> None:
    """Update audit data and remove request-only IGDB fields before writing database records."""
    _update_issue_audit_data(
        og_data=og_data,
        item_type=item_type,
        youtube_url=youtube_url,
        issue_submission=issue_submission,
        better_availability=better_availability,
    )
    if item_type.startswith('game'):
        for field in ('games', 'involved_companies', 'total_rating'):
            json_data.pop(field, None)


def _build_database_json_path(base_dir: str, item_id: int | str, pattern: re.Pattern, label: str) -> str:
    """Build a database JSON path from an expected identifier format."""
    item_id_text = str(item_id)
    if not pattern.fullmatch(item_id_text):
        raise ValueError(f'Invalid {label}: {item_id_text}')

    return os.path.join(os.path.abspath(base_dir), f'{item_id_text}{JSON_EXTENSION}')


def _write_item_files(database_path: str, item_type: str, og_data: dict) -> None:
    """Write the updated database item files."""
    destination_filenames = [
        _build_database_json_path(
            base_dir=database_path,
            item_id=og_data['id'],
            pattern=DATABASE_ITEM_ID_PATTERN,
            label='database item id',
        ),
    ]

    if item_type == 'movie':
        try:
            if og_data["imdb_id"]:
                destination_filenames.append(
                    _build_database_json_path(
                        base_dir=imdb_path,
                        item_id=og_data['imdb_id'],
                        pattern=IMDB_ID_PATTERN,
                        label='IMDb id',
                    ),
                )
        except KeyError as e:
            print_github_error(f'Error getting imdb_id: {e}')

    for filename in destination_filenames:
        destination_dir = os.path.dirname(filename)
        os.makedirs(name=destination_dir, exist_ok=True)  # create directory if it doesn't exist

        with open(filename, "w") as dest_f:
            json.dump(obj=og_data, indent=4, fp=dest_f, sort_keys=True)


class YouTubeAvailabilityLevel(IntEnum):
    UNAVAILABLE = 0
    ALLOWLIST = 1
    BLOCKLIST = 2
    WORLDWIDE = 3


@dataclass(frozen=True)
class YouTubeAvailability:
    region_summary: str
    level: YouTubeAvailabilityLevel | None = None
    country_codes: frozenset[str] = frozenset()
    us_blocked: bool = False
    age_restricted: bool = False

    @property
    def icon(self) -> str:
        """Return the icon for this video's regional availability."""
        if self.us_blocked:
            return ':x:'
        return {
            YouTubeAvailabilityLevel.UNAVAILABLE: ':x:',
            YouTubeAvailabilityLevel.ALLOWLIST: ':orange_circle:',
            YouTubeAvailabilityLevel.BLOCKLIST: ':yellow_circle:',
            YouTubeAvailabilityLevel.WORLDWIDE: ':green_circle:',
            None: ':grey_question:',
        }[self.level]

    @property
    def description(self) -> str:
        """Describe the region policy and playback restrictions."""
        description = f'{self.icon} {self.region_summary}'
        if self.us_blocked:
            description += ' (US unavailable)'
        if self.age_restricted:
            description += ' (age-restricted)'
        return description

    @property
    def review_level(self) -> YouTubeAvailabilityLevel | None:
        """Return the availability level used by the replacement review policy."""
        return YouTubeAvailabilityLevel.UNAVAILABLE if self.us_blocked or self.age_restricted else self.level

    def is_better_than(self, existing: YouTubeAvailability) -> bool:
        """Compare availability levels, then country coverage within a level."""
        level = self.review_level
        existing_level = existing.review_level
        if level is None or existing_level is None:
            return False
        if level != existing_level:
            return level > existing_level
        if level == YouTubeAvailabilityLevel.ALLOWLIST:
            return self.country_codes > existing.country_codes
        if level == YouTubeAvailabilityLevel.BLOCKLIST:
            return self.country_codes < existing.country_codes
        return False

    def viewable_regions(self, region_codes: frozenset[str]) -> frozenset[str] | None:
        """Expand YouTube's region restriction over the codes used in a review."""
        match self.level:
            case YouTubeAvailabilityLevel.WORLDWIDE:
                return region_codes
            case YouTubeAvailabilityLevel.BLOCKLIST:
                return region_codes - self.country_codes
            case YouTubeAvailabilityLevel.ALLOWLIST:
                return self.country_codes
            case YouTubeAvailabilityLevel.UNAVAILABLE:
                return frozenset()
            case _:
                return None


@dataclass(frozen=True)
class YouTubeReview:
    url: str | None
    availability: YouTubeAvailability
    found: bool
    errors: tuple[str, ...] = ()
    duration: str = ':grey_question: Unknown'
    availability_details: dict | None = None

    @property
    def video_link(self) -> str:
        """Format the link used in the issue review comment."""
        return f'[YouTube]({self.url})' if self.url else 'Unavailable'


def _has_better_youtube_availability(submitted: YouTubeReview | None, existing: YouTubeReview | None) -> bool:
    """Check whether a valid submission improves confirmed YouTube availability."""
    return bool(
        submitted and not submitted.errors and existing and submitted.availability.is_better_than(existing.availability)
    )


def _store_youtube_theme(data: dict, url: str, review: YouTubeReview | None) -> None:
    """Save the theme URL and any availability confirmed by its issue review."""
    old_url = data.get('youtube_theme_url')
    data['youtube_theme_url'] = url
    if review is not None and review.availability_details is not None:
        data[YOUTUBE_AVAILABILITY_FIELD] = _youtube_availability_snapshot(
            details=review.availability_details,
            previous=data.get(YOUTUBE_AVAILABILITY_FIELD) or {},
            checked_on=datetime.now(timezone.utc).date().isoformat(),
        )
    elif url != old_url:
        data.pop(YOUTUBE_AVAILABILITY_FIELD, None)


def process_item_id(item_type: str,
                    item_id: int | str,
                    youtube_url: Optional[str] = None,
                    issue_submission: Optional[dict] = None,
                    *,
                    youtube_review: Optional[YouTubeReview] = None) -> dict:
    review_only = youtube_review is not None and not youtube_review.found
    database_path, item_id, json_data = _load_item_data(item_type=item_type, item_id=item_id)

    item_file = os.path.join(database_path, f"{item_id}.json")
    if not json_data and getattr(args, 'daily_update', False) and item_type in TMDB_ID_EXPORTS:
        return _load_existing_item_data(item_file=item_file)

    og_data = _load_existing_item_data(item_file=item_file) if json_data or review_only else {}
    existing_review = None
    if youtube_review is not None:
        existing_review = _write_youtube_review(submitted=youtube_review, existing_url=og_data.get('youtube_theme_url'))
        youtube_url = youtube_review.url

    if not json_data:
        return {}
    print(f'processing {item_type}: id {item_id}')

    try:
        json_data['id']
    except KeyError as e:
        exception_writer(
            error=Exception(f'Error processing game: {e}'),
            name='igdb',
            end_program=True,
        )

    try:
        issue_update = getattr(args, 'issue_update', False)
    except NameError:
        issue_update = False
    if issue_update:
        _write_anime_marker(item_type=item_type, json_data=json_data)
        _write_issue_metadata_files(item_type=item_type, json_data=json_data, youtube_url=youtube_url)

    if review_only:
        return {}

    if issue_update:
        _apply_issue_update(
            item_type=item_type,
            json_data=json_data,
            og_data=og_data,
            youtube_url=youtube_url,
            issue_submission=issue_submission,
            better_availability=_has_better_youtube_availability(youtube_review, existing_review),
        )

    og_data.update(json_data)
    if youtube_url:
        _store_youtube_theme(data=og_data, url=youtube_url, review=youtube_review)

    clean_old_data(data=og_data, item_type=item_type)
    _write_item_files(database_path=database_path, item_type=item_type, og_data=og_data)
    return og_data


def clean_old_data(data: dict, item_type: str) -> None:
    # remove old data
    if item_type == 'game':
        try:
            del data['igdb_id']
        except KeyError:
            pass


def update_contributor_info(original: bool, base_dir: str) -> None:
    contributor_file_path = os.path.join(os.path.dirname(base_dir), 'contributors.json')

    os.makedirs(name=os.path.dirname(contributor_file_path), exist_ok=True)  # create directory if it doesn't exist

    if not os.path.exists(contributor_file_path):  # create file if it doesn't exist
        with open(contributor_file_path, 'w+') as contributor_f:
            json.dump(obj={}, indent=4, fp=contributor_f, sort_keys=True)

    with open(contributor_file_path, 'r') as contributor_f:
        contributor_data = json.load(contributor_f)
        try:
            contributor_data[os.environ['ISSUE_AUTHOR_USER_ID']]
        except KeyError:
            contributor_data[os.environ['ISSUE_AUTHOR_USER_ID']] = {
                'items_added': 1 if original else 0,
                'items_edited': 0 if original else 1
            }
        else:
            if original:
                contributor_data[os.environ['ISSUE_AUTHOR_USER_ID']]['items_added'] += 1
            else:
                contributor_data[os.environ['ISSUE_AUTHOR_USER_ID']]['items_edited'] += 1

    with open(contributor_file_path, 'w') as contributor_f:
        json.dump(obj=contributor_data, indent=4, fp=contributor_f, sort_keys=True)


def _load_issue_submission_values(database_url: Optional[str],
                                  youtube_url: Optional[str]) -> tuple[Optional[str], Optional[str], dict]:
    """Load missing issue-update values from the submission file."""
    issue_submission = {}
    if not database_url or not youtube_url:
        issue_submission = process_submission()

    if not database_url:
        database_url = issue_submission['database_url'].strip()

    if not youtube_url:
        youtube_url = issue_submission['youtube_theme_url']

    return database_url, youtube_url, issue_submission


def _match_database_url(database_url: str) -> tuple[Optional[str], Optional[str]]:
    """Return the item type and ID for a supported database link, if any."""
    database_url = database_url.strip()
    for item_type, regex in DATABASE_URL_PATTERNS.items():
        match = re.match(regex, database_url)
        if match:
            return item_type, match.group(1)

    return None, None


def process_issue_update(database_url: Optional[str] = None, youtube_url: Optional[str] = None) -> str | bool:
    _write_issue_comment_header()
    database_url, youtube_url, issue_submission = _load_issue_submission_values(
        database_url=database_url,
        youtube_url=youtube_url,
    )

    youtube_review = check_youtube(data={'youtube_theme_url': youtube_url})
    for error in youtube_review.errors:
        exception_writer(error=Exception(error), name='youtube')
    if not youtube_review.found:
        exception_writer(
            error=Exception('Error processing YouTube url'),
            name='youtube',
        )

    item_type, item_id = _match_database_url(database_url=database_url)
    if item_type:
        data = process_item_id(
            item_type=item_type,
            item_id=item_id,
            issue_submission=issue_submission,
            youtube_review=youtube_review,
        )
        return item_type if data else False

    _write_youtube_review(submitted=youtube_review)
    exception_writer(
        error=ValueError(
            'Invalid Database URL. Use an HTTPS link to a TMDB movie, collection, or TV show, or an IGDB game, '
            'collection, or franchise. See the examples in the request form.'
        ),
        name='database URL',
    )
    return False


def parse_youtube_duration_seconds(duration: str | None, *, default: int = 0) -> int:
    """Parse an ISO 8601 YouTube duration string (e.g., 'PT4M13S') into total seconds.

    Uses isodate library for proper ISO 8601 parsing. Returns the default if the format is invalid or empty.
    """
    if not duration or not isinstance(duration, str):
        return default
    try:
        parsed = isodate.parse_duration(duration)
        return int(parsed.total_seconds())
    except (isodate.ISO8601Error, ValueError, AttributeError):
        return default


def is_age_restricted(content_details: dict) -> bool:
    """Check if video has age restriction."""
    rating = (content_details or {}).get('contentRating', {})
    return rating.get('ytRating') == 'ytAgeRestricted'


def is_available_in_us(content_details: dict) -> bool:
    """Check if video is available in the USA."""
    restrictions = (content_details or {}).get('regionRestriction') or {}
    allowed = restrictions.get('allowed')
    if allowed is not None:
        return 'US' in allowed
    return 'US' not in (restrictions.get('blocked') or [])


def is_public_or_unlisted(status: dict) -> bool:
    """Check if video is public or accessible by an unlisted link."""
    privacy = (status or {}).get('privacyStatus', '')
    return privacy in ('public', 'unlisted')


def is_valid_duration(
        content_details: dict,
        min_seconds: int = MIN_THEME_DURATION_SECONDS,
        max_seconds: int = MAX_THEME_DURATION_SECONDS,
) -> tuple[bool, int]:
    """Check if video duration is within acceptable range.

    Returns:
        tuple: (is_valid, total_seconds)
    """
    duration_str = content_details.get('duration', '')
    total_seconds = parse_youtube_duration_seconds(duration_str)
    is_valid = min_seconds <= total_seconds <= max_seconds
    return is_valid, total_seconds


def validate_youtube_requirements(
        item: dict,
        min_seconds: int = MIN_THEME_DURATION_SECONDS,
        max_seconds: int = MAX_THEME_DURATION_SECONDS,
) -> list[str]:
    """Validate YouTube video against ThemerrDB requirements.

    Returns a list of error messages. Empty list means all validations passed.
    Requirements:
      1) no age restriction
      2) available in the USA
      3) length between 0:15 and 10:00 (inclusive) by default
      4) video is public or unlisted
    """
    errors = []
    content_details = (item or {}).get('contentDetails', {})
    status = (item or {}).get('status', {})

    # 1) Age restriction
    if is_age_restricted(content_details):
        errors.append('Video is age-restricted on YouTube.')

    # 2) Regional availability (USA)
    if not is_available_in_us(content_details):
        errors.append('Video is not available in the USA.')

    # 3) Duration check
    is_valid, total_seconds = is_valid_duration(content_details, min_seconds, max_seconds)
    if not is_valid:
        if total_seconds < min_seconds:
            errors.append(f'Video is too short: {total_seconds}s (minimum {min_seconds}s).')
        elif total_seconds > max_seconds:
            errors.append(f'Video is too long: {total_seconds}s (maximum {max_seconds}s).')

    # 4) Privacy status
    if not is_public_or_unlisted(status):
        privacy = status.get('privacyStatus', 'unknown')
        errors.append(f'Video must be public or unlisted (current status: {privacy}).')

    return errors


def _summarize_youtube_region_codes(country_codes: frozenset[str]) -> str:
    """Show short lists inline and use a count for long lists."""
    if len(country_codes) > MAX_INLINE_YOUTUBE_REGION_CODES:
        return f'{len(country_codes)} regions'
    return ', '.join(sorted(country_codes))


def _describe_youtube_availability(item: dict) -> YouTubeAvailability:
    """Describe and rank where YouTube reports the video is viewable."""
    status = item.get('status') or {}
    if status.get('privacyStatus') == 'private':
        return YouTubeAvailability('None (private video)', YouTubeAvailabilityLevel.UNAVAILABLE)
    if not is_public_or_unlisted(status):
        return YouTubeAvailability('Unknown (video visibility unavailable)')

    content_details = item.get('contentDetails') or {}
    restrictions = content_details.get('regionRestriction') or {}
    allowed = restrictions.get('allowed')
    blocked = restrictions.get('blocked')
    country_codes = frozenset()
    if allowed is not None:
        if not allowed:
            return YouTubeAvailability('None (blocked worldwide)', YouTubeAvailabilityLevel.UNAVAILABLE)
        level = YouTubeAvailabilityLevel.ALLOWLIST
        country_codes = frozenset(allowed)
        regions = f'Only in {_summarize_youtube_region_codes(country_codes)}'
    elif blocked:
        level = YouTubeAvailabilityLevel.BLOCKLIST
        country_codes = frozenset(blocked)
        regions = f'Worldwide except {_summarize_youtube_region_codes(country_codes)}'
    else:
        level = YouTubeAvailabilityLevel.WORLDWIDE
        regions = 'Worldwide'

    return YouTubeAvailability(
        regions,
        level,
        country_codes,
        us_blocked=not is_available_in_us(content_details),
        age_restricted=is_age_restricted(content_details),
    )


def _describe_youtube_duration(content_details: dict) -> str:
    """Format the video duration and grade from the theme guidelines."""
    total_seconds = parse_youtube_duration_seconds(content_details.get('duration'), default=-1)
    if total_seconds < 0:
        return ':grey_question: Unknown'

    if not MIN_THEME_DURATION_SECONDS <= total_seconds <= MAX_THEME_DURATION_SECONDS:
        grade, icon = 'F', ':x:'
    elif total_seconds <= 60:
        grade, icon = 'A', ':green_circle:'
    elif total_seconds <= 120:
        grade, icon = 'B', ':yellow_circle:'
    elif total_seconds <= 165:
        grade, icon = 'C', ':orange_circle:'
    else:
        grade, icon = 'D', ':red_circle:'

    minutes, seconds = divmod(total_seconds, 60)
    return f'{icon} {minutes}:{seconds:02d} ({grade})'


def _lookup_youtube_video(video_id: str) -> dict | None:
    """Read the video details shared by availability reporting and submission validation."""
    youtube_api_key = os.environ.get('YOUTUBE_API_KEY')
    if not youtube_api_key:
        raise ValueError('YOUTUBE_API_KEY environment variable is not set')

    youtube = build('youtube', 'v3', developerKey=youtube_api_key)
    response = youtube.videos().list(part='snippet,contentDetails,status', id=video_id).execute()
    items = response.get('items') or []
    if len(items) > 1:
        raise ValueError("Error processing YouTube url: multiple videos found, but URL doesn't indicate a playlist")
    return next(iter(items), None)


def _youtube_video_id(url: str) -> str | None:
    """Extract the ID from a YouTube theme URL."""
    video_id_match = re.search(
        r'(?:youtube\.com/(?:watch\?v=|embed/|v/)|youtu\.be/)([a-zA-Z0-9_-]{11})',
        url,
    )
    return video_id_match.group(1) if video_id_match else None


def check_youtube(data: dict) -> YouTubeReview:
    """Look up a theme video and collect its availability, duration, and validation results."""
    # Strip playlist parameters before extracting the video ID.
    raw_url = (data['youtube_theme_url'] or '').strip()
    url = re.split(r'[?&]list=', raw_url, maxsplit=1)[0]
    video_id = _youtube_video_id(url)
    if not video_id:
        error = f'Error processing YouTube url: Could not extract video ID from URL: {url}'
        return YouTubeReview(
            None,
            YouTubeAvailability('Unknown (invalid YouTube link)'),
            found=False,
            errors=(error,),
        )

    canonical_url = f'https://www.youtube.com/watch?v={video_id}'
    unavailable = YouTubeAvailability('None (video unavailable)', YouTubeAvailabilityLevel.UNAVAILABLE)
    try:
        item = _lookup_youtube_video(video_id)
        if item is None:
            error = f'Error processing YouTube url: Video not found or unavailable: {video_id}'
            return YouTubeReview(canonical_url, unavailable, found=False, errors=(error,))
        errors = tuple(f'YouTube validation failed: {error}' for error in validate_youtube_requirements(item=item))
        return YouTubeReview(
            canonical_url,
            _describe_youtube_availability(item),
            found=True,
            errors=errors,
            duration=_describe_youtube_duration(item.get('contentDetails') or {}),
            availability_details=_youtube_availability_details(video_id, item) if not errors else None,
        )
    except HttpError as error:
        lookup_error = f'YouTube API error: {error.reason}'
        if error.status_code == 404:
            return YouTubeReview(canonical_url, unavailable, found=False, errors=(lookup_error,))
    except Exception as error:
        lookup_error = str(error)

    return YouTubeReview(
        canonical_url,
        YouTubeAvailability('Unknown (YouTube lookup failed)'),
        found=False,
        errors=(lookup_error,),
    )


def _youtube_availability_details(video_id: str, item: dict | None) -> dict:
    """Normalize public YouTube availability for storage and change detection."""
    if item is None:
        return {'video_id': video_id, 'status': 'unavailable', 'reason': 'not_returned'}

    status = item['status']
    content_details = item.get('contentDetails') or {}
    restrictions = content_details.get('regionRestriction') or {}
    # An empty allowlist blocks every region. An empty blocklist permits every region.
    regions = {kind: sorted(set(codes)) for kind, codes in restrictions.items() if kind == 'allowed' or codes}
    details = {
        'video_id': video_id,
        'status': 'available',
        'privacy_status': status['privacyStatus'],
        'embeddable': status.get('embeddable'),
        'age_restricted': is_age_restricted(content_details),
        'region_restriction': regions,
    }
    if details['privacy_status'] == 'private':
        details.update(status='unavailable', reason='private')
    elif regions.get('allowed') == []:
        details.update(status='unavailable', reason='blocked_worldwide')
    return details


def _youtube_availability_snapshot(details: dict, previous: dict, checked_on: str) -> dict:
    """Advance the change date only when the observed availability changes."""
    previous_details = {
        key: value for key, value in previous.items() if key not in ('checked_on', 'changed_on')
    }
    return {
        **details,
        'checked_on': checked_on,
        'changed_on': previous['changed_on'] if details == previous_details else checked_on,
    }


def _refresh_youtube_availability(snapshots: dict[str, dict], video_ids: list[str], api_key: str) -> None:
    """Refresh one week's daily share of unique videos, oldest checks first."""
    today = datetime.now(timezone.utc).date()
    checked_on = today.isoformat()
    cutoff = (today - timedelta(days=YOUTUBE_AVAILABILITY_REFRESH_DAYS)).isoformat()
    batch_size = YOUTUBE_AVAILABILITY_BATCH_SIZE
    limit = ceil(len(video_ids) / (batch_size * YOUTUBE_AVAILABILITY_REFRESH_DAYS)) * batch_size
    ordered = sorted((snapshots.get(video_id, {}).get('checked_on', ''), video_id) for video_id in video_ids)
    due = [video_id for last_checked, video_id in ordered[:limit] if last_checked <= cutoff]
    if not due:
        return

    try:
        videos = build('youtube', 'v3', developerKey=api_key).videos()
        for offset in range(0, len(due), batch_size):
            batch = due[offset:offset + batch_size]
            response = videos.list(
                id=','.join(batch),
                part='contentDetails,status',
                fields='pageInfo(totalResults),items(id,status(privacyStatus,embeddable),'
                       'contentDetails(regionRestriction,contentRating(ytRating)))',
            ).execute()
            found = {item['id']: item for item in response.get('items', [])}
            if len(found) != response['pageInfo']['totalResults'] or found.keys() - set(batch):
                raise ValueError('Unexpected videos.list response')
            snapshots.update({
                video_id: _youtube_availability_snapshot(
                    details=_youtube_availability_details(video_id, found.get(video_id)),
                    previous=snapshots.get(video_id, {}),
                    checked_on=checked_on,
                )
                for video_id in batch
            })
    except Exception as error:
        # API exceptions can include the request URL and its key. Stop spending quota on this run.
        print_github_warning(f'YouTube availability refresh stopped ({type(error).__name__})')


def _load_youtube_availability() -> tuple[dict[str, list[tuple[str, str, dict]]], dict[str, dict]]:
    """Group stored themes by video ID and retain the newest observation for each video."""
    themes = defaultdict(list)
    snapshots = {}
    for item_type, database in databases.items():
        for path in sorted(Path(database['path']).glob('*.json')):
            if not DATABASE_ITEM_ID_PATTERN.fullmatch(path.stem):
                continue
            data = _load_existing_item_data(item_file=str(path))
            youtube_url = data.get('youtube_theme_url')
            video_id = _youtube_video_id(youtube_url or '')
            if not video_id:
                continue
            themes[video_id].append((item_type, database['path'], data))
            previous = data.get(YOUTUBE_AVAILABILITY_FIELD) or {}
            saved = snapshots.get(video_id, {})
            if previous.get('video_id') == video_id and previous.get('checked_on', '') > saved.get('checked_on', ''):
                snapshots[video_id] = previous
    return themes, snapshots


def _apply_youtube_availability(records: list[tuple[str, str, dict]], snapshot: dict | None) -> list[dict]:
    """Update records sharing one video and return their entries for the unavailable report."""
    unavailable = []
    for item_type, database_path, data in records:
        if data.get(YOUTUBE_AVAILABILITY_FIELD) != snapshot:
            if snapshot is None:
                del data[YOUTUBE_AVAILABILITY_FIELD]
            else:
                data[YOUTUBE_AVAILABILITY_FIELD] = snapshot
            _write_item_files(database_path=database_path, item_type=item_type, og_data=data)
        if snapshot and snapshot['status'] == 'unavailable':
            unavailable.append({
                'item_type': item_type,
                'id': data['id'],
                'title': data.get('title') or data.get('name'),
                'youtube_theme_url': data['youtube_theme_url'],
                'reason': snapshot['reason'],
                'checked_on': snapshot['checked_on'],
                'changed_on': snapshot['changed_on'],
            })
    return unavailable


def _update_youtube_availability() -> None:
    """Update per-item YouTube metadata and the public list of globally unavailable themes."""
    themes, snapshots = _load_youtube_availability()
    api_key = os.environ.get('YOUTUBE_API_KEY')
    if api_key:
        _refresh_youtube_availability(snapshots, list(themes), api_key)

    unavailable = []
    for video_id, records in themes.items():
        unavailable.extend(_apply_youtube_availability(records, snapshots.get(video_id)))

    report = {
        'videos_checked': len(snapshots),
        'videos_total': len(themes),
        'items': sorted(unavailable, key=lambda item: (item['item_type'], int(item['id']))),
    }
    report_path = Path('database/unavailable_themes.json')
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')


def _format_youtube_region_overview(
        availability: YouTubeAvailability,
        regions: frozenset[str] | None,
        exclusive_count: int | None,
) -> str:
    """Summarize total coverage and the regions only this video reaches."""
    if not regions:
        return availability.description
    unit = 'region' if len(regions) == 1 else 'regions'
    overview = f'{availability.icon} **{len(regions)} {unit}**'
    if exclusive_count is not None:
        overview += f' · {exclusive_count} only here'
    if availability.age_restricted:
        overview += ' (age-restricted)'
    return overview


def _youtube_region_label(code: str) -> str:
    """Label known regions with their name and code."""
    if code == 'US':
        return 'United States (US)'
    country = countries_by_alpha2.get(code)
    return f'{country.name} ({code})' if country else code


def _youtube_region_status(code: str, regions: frozenset[str] | None) -> str:
    """Indicate whether this video is viewable in the region."""
    if regions is None:
        return ':grey_question:'
    return ':white_check_mark:' if code in regions else ':x:'


def _youtube_region_row(code: str, submitted: frozenset[str] | None, existing: frozenset[str] | None) -> str:
    """Format a row comparing the two videos in one region."""
    return (
        f'| {_youtube_region_label(code)} | {_youtube_region_status(code, submitted)} '
        f'| {_youtube_region_status(code, existing)} |'
    )


def _youtube_region_details(rows: list[str]) -> list[str]:
    """Wrap the supplied Markdown in a GitHub disclosure block."""
    return ['', '<details>', '<summary>Region details</summary>', '', *rows, '', '</details>']


def _format_youtube_comparison(submitted: YouTubeReview, existing: YouTubeReview) -> list[str]:
    """Show the review overview and US row, followed by collapsible region rows."""
    region_codes = ISO_REGION_CODES | submitted.availability.country_codes | existing.availability.country_codes
    submitted_regions = submitted.availability.viewable_regions(region_codes)
    existing_regions = existing.availability.viewable_regions(region_codes)
    gained = lost = frozenset()
    submitted_only = existing_only = None
    if submitted_regions is not None and existing_regions is not None:
        gained = submitted_regions - existing_regions
        lost = existing_regions - submitted_regions
        submitted_only, existing_only = len(gained), len(lost)

    submitted_overview = _format_youtube_region_overview(submitted.availability, submitted_regions, submitted_only)
    existing_overview = _format_youtube_region_overview(existing.availability, existing_regions, existing_only)
    rows = [
        '| | Submitted | Existing |',
        '| --- | --- | --- |',
        f'| Video URL | {submitted.video_link} | {existing.video_link} |',
        f'| Duration | {submitted.duration} | {existing.duration} |',
        f'| Region overview | {submitted_overview} | {existing_overview} |',
        _youtube_region_row('US', submitted_regions, existing_regions),
    ]
    detail_rows = ['| Region | Submitted | Existing |', '| --- | --- | --- |']
    for group in (gained, lost, region_codes - gained - lost):
        detail_rows.extend(
            _youtube_region_row(code, submitted_regions, existing_regions)
            for code in sorted(group - {'US'}, key=_youtube_region_label)
        )
    return rows + _youtube_region_details(detail_rows)


def _format_single_youtube_review(submitted: YouTubeReview) -> list[str]:
    """Show the availability and duration when there is no existing video."""
    availability = submitted.availability
    rows = [
        '| Theme | Video | Available regions | Duration |',
        '| --- | --- | --- | --- |',
        f'| Submitted | {submitted.video_link} | {availability.description} | {submitted.duration} |',
    ]
    if len(availability.country_codes) > MAX_INLINE_YOUTUBE_REGION_CODES:
        list_type = 'allowed' if availability.level == YouTubeAvailabilityLevel.ALLOWLIST else 'blocked'
        codes = ', '.join(sorted(availability.country_codes))
        rows.extend(_youtube_region_details([f'- **Submitted {list_type} regions** {codes}']))
    return rows


def _write_youtube_review(submitted: YouTubeReview, existing_url: str | None = None) -> YouTubeReview | None:
    """Write the comparison table and return the existing video's review."""
    if existing_url:
        existing = submitted if existing_url == submitted.url else check_youtube({'youtube_theme_url': existing_url})
        rows = _format_youtube_comparison(submitted, existing)
    else:
        existing = None
        rows = _format_single_youtube_review(submitted)

    with open(ISSUE_UPDATE_FILES['comment'], 'a', encoding='utf-8') as comment_file:
        comment_file.write('\n' + '\n'.join(rows) + '\n')
    return existing


def process_submission() -> dict:
    with open(file=ISSUE_UPDATE_FILES['submission']) as file:
        data = json.load(file)

    required_keys = ['database_url', 'youtube_theme_url']
    error = False
    for key in required_keys:
        if key not in data:
            error = True
            exception_writer(
                error=Exception(f'Key {key} not found in issue body, please undo changes made to the issue headings'),
                name='submission',
            )
        if not data.get(key):
            error = True
            exception_writer(
                error=Exception(f'Key {key} is empty in issue body, please ensure a valid value is provided'),
                name='submission',
            )

    if error:
        exception_writer(
            error=Exception('Error processing issue body, please edit and correct the issue body.'),
            name='submission',
            end_program=True,
        )

    return data


def parse_args(args_list: list) -> argparse.Namespace:
    # setup arguments using argparse
    parser = argparse.ArgumentParser(description="Add theme song to database.")
    parser.add_argument('--daily_update', action='store_true', help='Run in daily update mode.')
    parser.add_argument('--issue_update', action='store_true', help='Run in issue update mode.')
    parser.add_argument('--leaderboard_update', action='store_true', help='Build the contributor leaderboard only.')

    global args
    args = parser.parse_args(args_list)

    return args


def _read_tmdb_export_ids(export_name: str, export_date: str) -> set[int]:
    """Download and validate one complete TMDB JSON Lines export."""
    filename = f'{export_name}_{export_date}.json.gz'
    response = requests.get(f'https://files.tmdb.org/p/exports/{filename}', timeout=30)
    response.raise_for_status()

    ids = set()
    with gzip.GzipFile(fileobj=BytesIO(response.content)) as export:
        for line in export:
            record = json.loads(line)
            item_id = record.get('id') if isinstance(record, dict) else None
            if type(item_id) is not int or item_id <= 0:
                raise ValueError(f'Invalid TMDB ID in {filename}')
            ids.add(item_id)

    if not ids:
        raise ValueError(f'Empty TMDB export: {filename}')
    return ids


def _load_tmdb_export_ids(export_date: str) -> dict[str, set[int]]:
    """Return the daily snapshot only when every required export is available."""
    ids_by_type = {}
    for item_type, export_names in TMDB_ID_EXPORTS.items():
        valid_ids = set()
        for name in export_names:
            try:
                valid_ids.update(_read_tmdb_export_ids(name, export_date))
            except (OSError, EOFError, ValueError, zlib.error) as error:
                print_github_warning(f'Skipping all TMDB removals; could not load {name} for {export_date}: {error}')
                return {}
        ids_by_type[item_type] = valid_ids
    return ids_by_type


def _remove_matching_imdb_file(item_id: int, imdb_id: str | None) -> None:
    """Remove the IMDb copy only when it points to the TMDB movie being removed."""
    if not isinstance(imdb_id, str) or not IMDB_ID_PATTERN.fullmatch(imdb_id):
        return
    imdb_file = Path(imdb_path) / f'{imdb_id}.json'
    if imdb_file.is_file() and json.loads(imdb_file.read_text(encoding='utf-8')).get('id') == item_id:
        imdb_file.unlink()


def _prune_unlisted_tmdb_items(item_type: str, valid_ids: set[int], export_day_start: int) -> None:
    """Remove unlisted items of one media type that predate the export day."""
    for item_file in Path(databases[item_type]['path']).glob('*.json'):
        if not item_file.is_file() or not DATABASE_ITEM_ID_PATTERN.fullmatch(item_file.stem):
            continue
        item_id = int(item_file.stem)
        if item_id in valid_ids:
            continue
        data = json.loads(item_file.read_text(encoding='utf-8'))
        # A theme approved today may refer to an item TMDB added after the export was generated.
        if data.get('youtube_theme_added', 0) >= export_day_start:
            continue
        if item_type == 'movie':
            _remove_matching_imdb_file(item_id=item_id, imdb_id=data.get('imdb_id'))
        item_file.unlink()
        print_github_warning(f'Removed {item_file} because {item_id} is absent from the TMDB daily ID exports')


def _prune_tmdb_items() -> None:
    """Remove stored items absent from today's complete TMDB ID exports."""
    export_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    ids_by_type = _load_tmdb_export_ids(export_date=export_day.strftime('%m_%d_%Y'))
    export_day_start = int(export_day.timestamp())
    for item_type, valid_ids in ids_by_type.items():
        _prune_unlisted_tmdb_items(item_type=item_type, valid_ids=valid_ids, export_day_start=export_day_start)


def _queue_daily_update_items() -> None:
    """Queue all existing database items for daily refresh."""
    for database in databases.values():
        try:
            all_db_items = os.listdir(path=database['path'])
        except FileNotFoundError:
            continue

        for next_item_file in all_db_items:
            if os.path.isfile(os.path.join(database['path'], next_item_file)):
                next_item_id = next_item_file.rsplit('.', 1)[0]
                queue.put((database['type'], next_item_id))


def _write_chunk_files(db: str, chunks: list) -> None:
    """Write paginated all-item JSON files for a database."""
    for page_number, chunk in enumerate(chunks, start=1):
        chunk_file = os.path.join(os.path.dirname(databases[db]['path']), f'all_page_{page_number}.json')
        with open(file=chunk_file, mode='w') as chunk_f:
            json.dump(obj=chunk, fp=chunk_f)


def _write_pages_file(db: str, all_items: list, chunks: list) -> None:
    """Write the page-count metadata for a database."""
    pages = {
        'count': len(all_items),
        'pages': len(chunks)
    }

    # get imdb count... number of files in imdb_path that start with tt
    if db == 'movie':
        pages['imdb_count'] = sum(1 for _ in Path(imdb_path).glob('tt*'))

    pages_file = os.path.join(os.path.dirname(databases[db]['path']), 'pages.json')
    with open(file=pages_file, mode='w') as pages_f:
        json.dump(obj=pages, fp=pages_f)


def _load_theme_timestamps(db: str, all_items: list) -> list:
    """Load theme-add timestamps for database plot generation."""
    timestamps = []
    for item_ in all_items:
        with open(file=os.path.join(databases[db]['path'], f'{item_["id"]}.json')) as item_f:
            item_data = json.load(item_f)
        timestamps.append(item_data['youtube_theme_added'])

    return timestamps


def _build_database_plot_values(timestamps: list) -> tuple[list, list]:
    """Build cumulative date and count values for the database size plot."""
    daily_counts = Counter(datetime.fromtimestamp(timestamp, timezone.utc).date().isoformat()
                           for timestamp in timestamps)
    x_values = sorted(daily_counts)
    y_values = list(accumulate(daily_counts[date] for date in x_values))

    today = datetime.now(timezone.utc).date().isoformat()
    if x_values[-1] < today:
        x_values.append(today)
        y_values.append(y_values[-1])

    return x_values, y_values


def _create_growth_figure(height: float) -> Figure:
    """Create a figure with the shared chart background."""
    width = CHART_WIDTH / 100
    fig = plt.figure(figsize=(width, height), facecolor='none')
    fig.add_artist(FancyBboxPatch(
        (0, 0), 1, 1, boxstyle='round,pad=0,rounding_size=0.018', mutation_aspect=width / height,
        transform=fig.transFigure, facecolor=CHART_BACKGROUND, edgecolor='none', zorder=-1,
    ))
    return fig


def _style_growth_axes(ax: Axes) -> None:
    """Apply the shared growth chart axis styles."""
    ax.set_axisbelow(True)
    ax.grid(axis='y', color=CHART_LINE, linewidth=0.7)
    ax.tick_params(axis='both', colors=CHART_MUTED, labelsize=9, length=0, pad=7)
    ax.yaxis.set_major_formatter(StrMethodFormatter('{x:,.0f}'))
    date_locator = mdates.AutoDateLocator(minticks=3)
    ax.xaxis.set_major_locator(date_locator)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(date_locator))
    ax.xaxis.get_offset_text().set(color=CHART_MUTED, fontsize=8)
    ax.spines[['top', 'right', 'left', 'bottom']].set_visible(False)


def _draw_growth_plot(ax: Axes, dates: list[float], counts: list[int], accent: str) -> None:
    """Draw an individual category's cumulative area chart."""
    _style_growth_axes(ax)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
    ax.fill_between(dates, counts, step='post', color=accent, alpha=0.20, linewidth=0)
    ax.step(dates, counts, where='post', color=accent, linewidth=2)
    ax.scatter(dates[-1], counts[-1], s=34, color=accent, zorder=3)
    ax.set_ylim(0, max(counts[-1] * 1.16, 1))


def _write_database_size_plot(db: str, all_items: list) -> tuple[list[float], list[int]]:
    """Write the category plot SVG and return its series for the combined chart."""
    timestamps = _load_theme_timestamps(db=db, all_items=all_items)
    dates, counts = _build_database_plot_values(timestamps=timestamps)
    x_dates = mdates.date2num(dates).tolist()
    title = databases[db]['title']
    accent = GROWTH_CHART_COLORS[db]
    svg_file = os.path.join(
        os.path.dirname(databases[db]['path']),
        f'{title.lower()}_plot.svg'.replace(' ', '_')
    )

    fig = _create_growth_figure(height=3)
    fig.text(0.036, 0.84, title, color=CHART_TEXT, size=20, weight='bold')
    fig.text(0.037, 0.745, 'Cumulative themes added', color=CHART_MUTED, size=10)
    fig.text(0.96, 0.84, f'{counts[-1]:,}', color=accent, size=21, weight='bold', ha='right')
    fig.text(0.96, 0.745, 'Themes in database', color=CHART_MUTED, size=10, ha='right')

    ax = fig.add_axes((0.09, 0.18, 0.87, 0.48), facecolor='none')
    _draw_growth_plot(ax, x_dates, counts, accent)
    padding = max((x_dates[-1] - x_dates[0]) * 0.02, 0.5)
    ax.set_xlim(x_dates[0] - padding, x_dates[-1] + padding)

    with matplotlib.rc_context({'svg.fonttype': 'none'}):
        fig.savefig(svg_file, format='svg', metadata={'Title': f'{title} database growth', 'Date': None})
    plt.close(fig)
    return x_dates, counts


def _create_database_growth_axes(subtitle: str) -> tuple[Figure, Axes]:
    """Create the figure and axes for a combined database growth chart."""
    fig = _create_growth_figure(height=4.5)
    fig.text(0.036, 0.894, 'Database Growth', color=CHART_TEXT, size=20, weight='bold')
    fig.text(0.037, 0.827, subtitle, color=CHART_MUTED, size=10)
    ax = fig.add_axes((0.084, 0.244, 0.872, 0.524), facecolor='none')
    return fig, ax


def _save_database_growth_chart(
        fig: Figure,
        ax: Axes,
        date_range: tuple[float, float],
        database_root: str,
        filename: str,
        title: str,
) -> None:
    """Set the date limits and legend, then publish a combined growth SVG."""
    first_date, last_date = date_range
    padding = max((last_date - first_date) * 0.02, 0.5)
    ax.set_xlim(first_date - padding, last_date + padding)
    ax.legend(
        loc='upper center', bbox_to_anchor=(0.5, -0.164), ncols=3, fontsize=10,
        labelcolor=CHART_TEXT, facecolor=CHART_PANEL, edgecolor=CHART_LINE, framealpha=1,
        borderpad=0.7, columnspacing=2.5, handlelength=2.8,
    )

    os.makedirs(database_root, exist_ok=True)
    with matplotlib.rc_context({'svg.fonttype': 'none'}):
        fig.savefig(os.path.join(database_root, filename), format='svg', metadata={'Title': title, 'Date': None})
    plt.close(fig)


def _write_database_growth_chart(
        growth: dict[str, tuple[list[float], list[int]]],
        database_root: str = 'database',
) -> None:
    """Plot all categories on the same date and logarithmic count axes."""
    today = mdates.date2num(datetime.now(timezone.utc).date())
    first_date = min((dates[0] for dates, _ in growth.values()), default=today - 365)
    last_date = max((dates[-1] for dates, _ in growth.values()), default=today)
    largest_count = max((counts[-1] for _, counts in growth.values()), default=0)

    fig, ax = _create_database_growth_axes('Cumulative themes added')
    fig.text(0.956, 0.827, 'Theme count · Log scale above 1', color=CHART_MUTED, size=10, ha='right')
    ax.set_yscale('symlog', linthresh=1, linscale=0.55)
    _style_growth_axes(ax)
    ax.set_ylim(0, max(1, largest_count) * 1.25)

    for db, accent in GROWTH_CHART_COLORS.items():
        if db not in databases:
            continue
        dates, counts = growth.get(db, ([first_date, last_date], [0, 0]))
        ax.step(
            [dates[0], *dates], [0, *counts], where='post',
            color=accent, linewidth=2.3, linestyle='-', label=f"{databases[db]['title']} ({counts[-1]:,})",
        )

    _save_database_growth_chart(
        fig, ax, (first_date, last_date), database_root, 'database_growth.svg', 'Database growth by category',
    )


def _write_stacked_database_growth_chart(
        growth: dict[str, tuple[list[float], list[int]]],
        database_root: str = 'database',
) -> None:
    """Stack category counts at every change date to show overall growth."""
    dates = sorted({date for category_dates, _ in growth.values() for date in category_dates})
    if not dates:
        today = mdates.date2num(datetime.now(timezone.utc).date())
        dates = [today - 365, today]

    bands = []
    labels = []
    colors = []
    for db, accent in GROWTH_CHART_COLORS.items():
        if db not in databases:
            continue
        category_dates, category_counts = growth.get(db, ([], []))
        changes = dict(zip(category_dates, category_counts))
        count = 0
        band = []
        for date in dates:
            count = changes.get(date, count)
            band.append(count)
        bands.append(band)
        labels.append(f"{databases[db]['title']} ({count:,})")
        colors.append(accent)

    totals = [sum(day_counts) for day_counts in zip(*bands)]
    fig, ax = _create_database_growth_axes('Cumulative themes by category')
    fig.text(0.956, 0.894, f'{totals[-1]:,}', color=CHART_TEXT, size=20, weight='bold', ha='right')
    fig.text(0.956, 0.827, 'Total themes', color=CHART_MUTED, size=10, ha='right')
    _style_growth_axes(ax)
    ax.yaxis.set_major_locator(MaxNLocator(nbins=5, integer=True))
    ax.stackplot(dates, *bands, labels=labels, colors=colors, step='post', alpha=0.70)
    ax.step(dates, totals, where='post', color=CHART_TEXT, linewidth=1.4, alpha=0.8)
    ax.set_ylim(0, max(1, totals[-1] * 1.10))
    _save_database_growth_chart(
        fig, ax, (dates[0], dates[-1]), database_root, 'database_growth_stacked.svg', 'Stacked database growth',
    )


def _write_database_outputs(db: str) -> tuple[list[float], list[int]] | None:
    """Write daily update outputs for one database and return its growth series."""
    items_per_page = 10
    all_items = sorted(databases[db]['all_items'], key=itemgetter('title'), reverse=False)
    pages_file = Path(databases[db]['path']).parent / 'pages.json'
    if not all_items and (db not in TMDB_ID_EXPORTS or not pages_file.is_file()):
        return

    chunks = [all_items[x:x + items_per_page] for x in range(0, len(all_items), items_per_page)]
    _write_chunk_files(db=db, chunks=chunks)
    _write_pages_file(db=db, all_items=all_items, chunks=chunks)
    if all_items:
        return _write_database_size_plot(db=db, all_items=all_items)


def _write_deployment_metadata() -> None:
    """Write the daily build timestamp and deployment badge data for the published site."""
    deployed_at = datetime.now(timezone.utc)
    metadata = {
        'deployed_at': deployed_at.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'schemaVersion': 1,
        'label': 'last deployment',
        'message': deployed_at.strftime('%Y-%m-%d'),
        'color': 'brightgreen',
    }
    os.makedirs('gh-pages-template', exist_ok=True)
    with open(os.path.join('gh-pages-template', 'deployment.json'), 'w', encoding='utf-8') as metadata_file:
        json.dump(metadata, metadata_file, indent=2)
        metadata_file.write('\n')


def _run_daily_update() -> None:
    """Run the daily update workflow."""
    _prune_tmdb_items()
    _queue_daily_update_items()

    # finish queue before writing `all` files
    queue.join()

    _update_youtube_availability()

    growth = {}
    for db in databases:
        series = _write_database_outputs(db=db)
        if series is not None:
            growth[db] = series

    _write_database_growth_chart(growth=growth)
    _write_stacked_database_growth_chart(growth=growth)
    build_top_contributor_images()
    _write_open_request_outputs()
    _write_deployment_metadata()


def main() -> None:
    if args.issue_update:
        process_issue_update()

    elif args.leaderboard_update:
        build_top_contributor_images()

    elif args.daily_update:
        _run_daily_update()


if __name__ == '__main__':
    args = parse_args(args_list=sys.argv[1:])
    main()
