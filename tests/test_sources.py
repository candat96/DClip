from __future__ import annotations

import httpx

from dclip.sources import handle_from_url, id_from_filename


def test_handle_from_tiktok_oembed(net):
    net.get(url__startswith="https://www.tiktok.com/oembed").respond(
        200, json={"author_unique_id": "abc", "author_name": "A B"})
    with httpx.Client() as http:
        assert handle_from_url("https://www.tiktok.com/@abc/video/7312345678901234567", http=http) == ("@abc", "link")


def test_handle_from_youtube_oembed(net):
    net.get(url__startswith="https://www.youtube.com/oembed").respond(
        200, json={"author_url": "https://www.youtube.com/@abc", "author_name": "Abc"})
    with httpx.Client() as http:
        assert handle_from_url("https://youtube.com/shorts/xyz123", http=http) == ("@abc", "link")


def test_handle_from_instagram_unknown():
    with httpx.Client() as http:
        assert handle_from_url("https://www.instagram.com/reel/xyz/", http=http) == ("", "")


def test_handle_from_url_error_is_empty(net):
    net.get(url__startswith="https://www.tiktok.com/oembed").respond(500)
    with httpx.Client() as http:
        assert handle_from_url("https://www.tiktok.com/@abc/video/1", http=http) == ("", "")


def test_id_from_filename():
    assert id_from_filename("snaptik_7312345678901234567_hd.mp4") == "7312345678901234567"
    assert id_from_filename("video.mp4") is None
    assert id_from_filename("20261218-123456.mp4") is None
