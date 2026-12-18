from __future__ import annotations

from dclip.links import search_links


def test_search_links_encodes_query():
    links = search_links("walmart price tag")
    assert [x["platform"] for x in links] == ["TikTok", "YouTube Shorts", "Instagram", "Reddit", "X"]
    by = {x["platform"]: x["url"] for x in links}
    assert by["TikTok"] == "https://www.tiktok.com/search/video?q=walmart%20price%20tag"
    assert by["YouTube Shorts"] == "https://www.youtube.com/results?search_query=walmart%20price%20tag&sp=EgIYAQ%253D%253D"
    assert by["Instagram"] == "https://www.instagram.com/explore/search/keyword/?q=walmart%20price%20tag"
    assert by["Reddit"] == "https://www.reddit.com/search/?q=walmart%20price%20tag&type=media"
    assert by["X"] == "https://x.com/search?q=walmart%20price%20tag&f=video"


def test_search_links_special_chars():
    url = search_links("costco's #1 deal & more")[0]["url"]
    assert url == "https://www.tiktok.com/search/video?q=costco%27s%20%231%20deal%20%26%20more"
