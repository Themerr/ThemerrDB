"""
test_youtube_validation.py

This module contains unit tests for the YouTube validation helpers in src.updater.
"""
# lib imports
import pytest

# local imports
from src.updater import (
    YouTubeReview,
    _describe_youtube_availability,
    _describe_youtube_duration,
    _format_youtube_comparison,
    parse_youtube_duration_seconds,
    is_age_restricted,
    is_available_in_us,
    is_public_or_unlisted,
    is_valid_duration,
    validate_youtube_requirements,
)


@pytest.mark.parametrize('status,content_details,expected', [
    ({}, {}, ':grey_question: Unknown (video visibility unavailable)'),
    ({'privacyStatus': 'public'}, {'regionRestriction': {'allowed': []}}, ':x: None (blocked worldwide)'),
    ({'privacyStatus': 'public'}, {'regionRestriction': {'blocked': []}}, ':green_circle: Worldwide'),
    (
        {'privacyStatus': 'public'},
        {'regionRestriction': {'blocked': ['FR', 'DE']}},
        ':yellow_circle: Worldwide except DE, FR',
    ),
    (
        {'privacyStatus': 'public'},
        {'regionRestriction': {'allowed': ['US']}, 'contentRating': {'ytRating': 'ytAgeRestricted'}},
        ':orange_circle: Only in US (age-restricted)',
    ),
])
def test_describe_youtube_availability(status, content_details, expected):
    availability = _describe_youtube_availability({'status': status, 'contentDetails': content_details})
    assert availability.description == expected


def test_compare_youtube_regions_shows_a_tradeoff_when_counts_match():
    status = {'privacyStatus': 'public'}
    submitted = _describe_youtube_availability({
        'status': status,
        'contentDetails': {'regionRestriction': {'allowed': ['US', 'XQ']}},
    })
    existing = _describe_youtube_availability({
        'status': status,
        'contentDetails': {
            'regionRestriction': {'allowed': ['CA', 'GB']},
            'contentRating': {'ytRating': 'ytAgeRestricted'},
        },
    })

    rows = _format_youtube_comparison(
        YouTubeReview(None, submitted, found=True),
        YouTubeReview(None, existing, found=True),
    )

    assert (
        '| Region overview | :orange_circle: **2 regions** · 2 only here | '
        ':x: **2 regions** · 2 only here (age-restricted) |'
    ) in rows
    assert '| United States (US) | :white_check_mark: | :x: |' in rows
    assert rows.index('| XQ | :white_check_mark: | :x: |') < rows.index('| Canada (CA) | :x: | :white_check_mark: |')


@pytest.mark.parametrize('duration,expected', [
    (None, ':grey_question: Unknown'),
    ('INVALID', ':grey_question: Unknown'),
    ('PT0S', ':x: 0:00 (F)'),
    ('PT14S', ':x: 0:14 (F)'),
    ('PT15S', ':green_circle: 0:15 (A)'),
    ('PT1M', ':green_circle: 1:00 (A)'),
    ('PT1M1S', ':yellow_circle: 1:01 (B)'),
    ('PT2M', ':yellow_circle: 2:00 (B)'),
    ('PT2M1S', ':orange_circle: 2:01 (C)'),
    ('PT2M45S', ':orange_circle: 2:45 (C)'),
    ('PT2M46S', ':red_circle: 2:46 (D)'),
    ('PT10M', ':red_circle: 10:00 (D)'),
    ('PT10M1S', ':x: 10:01 (F)'),
])
def test_describe_youtube_duration(duration, expected):
    assert _describe_youtube_duration({'duration': duration}) == expected


class TestParseYouTubeDurationSeconds:
    @pytest.mark.parametrize(
        "duration,expected",
        [
            ("PT30S", 30),
            ("PT29S", 29),
            ("PT4M13S", 253),
            ("PT5M", 300),
            ("PT1H2M3S", 3723),
            ("PT", 0),
            ("", 0),
            (None, 0),
            ("INVALID", 0),
        ],
    )
    def test_parse(self, duration, expected):
        assert parse_youtube_duration_seconds(duration) == expected


class TestIsAgeRestricted:
    def test_true(self):
        content_details = {"contentRating": {"ytRating": "ytAgeRestricted"}}
        assert is_age_restricted(content_details) is True

    def test_false_missing(self):
        assert is_age_restricted({}) is False

    def test_false_other_value(self):
        content_details = {"contentRating": {"ytRating": "ytUnrestricted"}}
        assert is_age_restricted(content_details) is False


class TestIsAvailableInUS:
    def test_worldwide_no_rr(self):
        assert is_available_in_us({}) is True

    def test_allowed_includes_us(self):
        cd = {"regionRestriction": {"allowed": ["US", "CA"]}}
        assert is_available_in_us(cd) is True

    def test_allowed_excludes_us(self):
        cd = {"regionRestriction": {"allowed": ["CA", "GB"]}}
        assert is_available_in_us(cd) is False

    def test_blocked_includes_us(self):
        cd = {"regionRestriction": {"blocked": ["US", "DE"]}}
        assert is_available_in_us(cd) is False

    def test_blocked_excludes_us(self):
        cd = {"regionRestriction": {"blocked": ["DE", "FR"]}}
        assert is_available_in_us(cd) is True

    def test_rr_present_but_empty(self):
        cd = {"regionRestriction": {}}
        assert is_available_in_us(cd) is True

    def test_unknown_region_structure_defaults_available(self):
        cd = {"regionRestriction": {"unknown": ["US"]}}
        assert is_available_in_us(cd) is True


class TestIsPublicOrUnlisted:
    def test_public(self):
        status = {"privacyStatus": "public"}
        assert is_public_or_unlisted(status) is True

    def test_private(self):
        status = {"privacyStatus": "private"}
        assert is_public_or_unlisted(status) is False

    def test_unlisted(self):
        status = {"privacyStatus": "unlisted"}
        assert is_public_or_unlisted(status) is True

    def test_missing(self):
        assert is_public_or_unlisted({}) is False


class TestIsValidDuration:
    def test_too_short(self):
        content_details = {"duration": "PT14S"}
        is_valid, seconds = is_valid_duration(content_details)
        assert is_valid is False
        assert seconds == 14

    def test_too_long(self):
        content_details = {"duration": "PT10M1S"}
        is_valid, seconds = is_valid_duration(content_details)
        assert is_valid is False
        assert seconds == 601

    def test_min_boundary(self):
        content_details = {"duration": "PT15S"}
        is_valid, seconds = is_valid_duration(content_details)
        assert is_valid is True
        assert seconds == 15

    def test_max_boundary(self):
        content_details = {"duration": "PT10M"}
        is_valid, seconds = is_valid_duration(content_details)
        assert is_valid is True
        assert seconds == 600

    def test_valid_middle(self):
        content_details = {"duration": "PT2M30S"}
        is_valid, seconds = is_valid_duration(content_details)
        assert is_valid is True
        assert seconds == 150

    def test_custom_range(self):
        content_details = {"duration": "PT45S"}
        is_valid, seconds = is_valid_duration(content_details, min_seconds=60, max_seconds=120)
        assert is_valid is False
        assert seconds == 45


class TestValidateYouTubeRequirements:
    @staticmethod
    def make_item(
            duration: str,
            rr: dict | None = None,
            age: str | None = None,
            privacy: str = "public",
    ) -> dict:
        content = {"duration": duration}
        if rr is not None:
            content["regionRestriction"] = rr
        if age is not None:
            content["contentRating"] = {"ytRating": age}
        status = {"privacyStatus": privacy}
        return {"contentDetails": content, "status": status}

    def test_short_video(self):
        item = self.make_item("PT14S")
        errors = validate_youtube_requirements(item)
        assert errors == ["Video is too short: 14s (minimum 15s)."]

    def test_long_video(self):
        item = self.make_item("PT10M1S")
        errors = validate_youtube_requirements(item)
        assert errors == ["Video is too long: 601s (maximum 600s)."]

    def test_boundary_min_ok(self):
        item = self.make_item("PT15S")
        errors = validate_youtube_requirements(item)
        assert len(errors) == 0

    def test_boundary_max_ok(self):
        item = self.make_item("PT10M")
        errors = validate_youtube_requirements(item)
        assert len(errors) == 0

    def test_age_restricted(self):
        item = self.make_item("PT1M", age="ytAgeRestricted")
        errors = validate_youtube_requirements(item)
        assert len(errors) == 1
        assert "age-restricted" in errors[0]

    def test_not_available_in_us_allowed(self):
        item = self.make_item("PT1M", rr={"allowed": ["CA"]})
        errors = validate_youtube_requirements(item)
        assert len(errors) == 1
        assert "USA" in errors[0]

    def test_not_available_in_us_blocked(self):
        item = self.make_item("PT1M", rr={"blocked": ["US", "CA"]})
        errors = validate_youtube_requirements(item)
        assert len(errors) == 1
        assert "USA" in errors[0]

    def test_private_video(self):
        item = self.make_item("PT1M", privacy="private")
        errors = validate_youtube_requirements(item)
        assert len(errors) == 1
        assert "public" in errors[0]
        assert "private" in errors[0]

    def test_unlisted_video(self):
        item = self.make_item("PT1M", privacy="unlisted")
        errors = validate_youtube_requirements(item)
        assert errors == []

    def test_unlisted_video_unavailable_in_us(self):
        item = self.make_item("PT1M", privacy="unlisted", rr={"blocked": ["US"]})
        assert validate_youtube_requirements(item) == ["Video is not available in the USA."]

    def test_multiple_errors(self):
        # Video that is too short, age-restricted, and private
        item = self.make_item("PT10S", age="ytAgeRestricted", privacy="private")
        errors = validate_youtube_requirements(item)
        assert len(errors) == 3
        assert any("too short" in e for e in errors)
        assert any("age-restricted" in e for e in errors)
        assert any("public" in e for e in errors)

    def test_success(self):
        item = self.make_item("PT2M", rr={"allowed": ["US", "CA"]})
        errors = validate_youtube_requirements(item)
        assert len(errors) == 0
