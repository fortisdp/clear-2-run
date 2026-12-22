import pytest

from clear2run.corpus.meta import INDEX_URL, build_meta, import_pages

SITE = "https://transparency.meta.com/policies/ad-standards"
INDEX = f"""<main><h1>Introduction to the Advertising Standards</h1>
<div><div>Dating Ads</div><div><div>Short dating rule.</div>
<div><a href="{SITE}/restricted/dating-ads/"><b>Learn more</b></a></div></div></div>
<p>See
<a href="https://transparency.meta.com/policies/community-standards/dating/">Dating ads</a></p>
<div><div>Profanity</div><div><span>Ads must not contain profanity.</span>
<div><a href="{SITE}/objectionable/profanity/"><b>Learn more</b></a></div></div></div></main>"""
DETAIL = """<main><h1>Dating Ads</h1><div id="Today-tabpanel">
<div><div class="big">Dating Ads</div><span>Only with permission.</span></div>
<div><div class="small">Guidelines</div><div><span>Ads can't promote:</span>
<ul><div><li><span>Affairs</span></li><ul><div><li>Including offers</li></div></ul></div></ul>
</div></div>
</div><div><span>AGE</span><span>✅ "Meet seniors"</span><span>❌ "Are you 18?"</span></div>
<div><a href="/enforcement/"><div>Enforcement</div></a></div></main>"""
COMMUNITY = """<main><nav><a href="/policies/community-standards/">Community Standards</a></nav>
<h1>Dating ads</h1><div id="Today-tabpanel">
<div><div class="big">Policy rationale</div><span>We protect users.</span></div>
<div><div class="small">We do not allow:</div><div><span>Deceptive tactics</span></div>
<div><span><b>Romance content</b></span></div>
<div><span>Fake love</span></div></div></div></main>"""


@pytest.fixture
def saved(tmp_path):
    folder = tmp_path / "saved"
    folder.mkdir()
    (folder / "Introduction.htm").write_text(INDEX)
    (folder / "Dating.html").write_text(DETAIL)
    return folder


def test_import_finds_page_address_by_title(saved, tmp_path):
    pages = import_pages(saved, tmp_path / "raw")
    assert [page.page_id for page in pages] == ["index", "restricted-dating-ads"]
    assert pages[1].url == INDEX_URL + "restricted/dating-ads/"


def test_detailed_page_replaces_short_rule(saved, tmp_path):
    sections = {
        " › ".join(section.path): section.text
        for section in build_meta(import_pages(saved, tmp_path / "raw"))
    }
    assert sections == {
        "Meta › Dating Ads": "Only with permission.",
        "Meta › Dating Ads › Guidelines": "Ads can't promote:\n- Affairs\n  - Including offers",
        "Meta › Dating Ads › Examples › Age": (
            '[allowed] "Meet seniors"\n[not allowed] "Are you 18?"'
        ),
        "Meta › Profanity": "Ads must not contain profanity.",
    }


def test_page_saved_without_text_is_reported(saved, tmp_path):
    (saved / "Empty.htm").write_text("<html><script>app()</script></html>")
    with pytest.raises(ValueError, match="Empty.htm"):
        import_pages(saved, tmp_path / "raw")


def test_main_page_is_required(saved, tmp_path):
    (saved / "Introduction.htm").unlink()
    with pytest.raises(ValueError, match="главной"):
        import_pages(saved, tmp_path / "raw")


def test_community_page_with_same_title_is_separate(saved, tmp_path):
    (saved / "Community.html").write_text(COMMUNITY)
    pages = import_pages(saved, tmp_path / "raw")
    assert sorted(page.page_id for page in pages) == [
        "community-standards-dating",
        "index",
        "restricted-dating-ads",
    ]
    sections = {
        " › ".join(section.path[2:]): section.text
        for section in build_meta(pages)
        if section.path[1] == "Community Standards"
    }
    assert sections == {
        "Dating ads › Policy rationale": "We protect users.",
        "Dating ads › We do not allow": "Deceptive tactics",
        "Dating ads › We do not allow › Romance content": "Fake love",
    }
