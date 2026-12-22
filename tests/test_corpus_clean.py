from clear2run.corpus.clean import build_google, parse_google
from clear2run.corpus.download import RawPage


def make_page(content, page_id="1", canonical="1"):
    html = f"""<html><head><link rel="canonical" href="https://g.test/{canonical}"></head>
    <body><h1>Alcohol</h1><div class="article-content-container">{content}</div></body></html>"""
    return RawPage(page_id, f"https://g.test/{page_id}", "2026-12-22T00:00:00+00:00", html)


def parse(content):
    return {section.path[-1]: section for section in parse_google(make_page(content))}


def test_heading_path_and_anchor():
    sections = parse(
        '<h2 id="7">Rules</h2><p>One</p><h3>Minors</h3><p>Two</p><h2><a name="9"></a>Next</h2>Three'
    )
    assert sections["Minors"].path == ["Google Ads", "Alcohol", "Rules", "Minors"]
    assert sections["Minors"].url == "https://g.test/1#7"
    assert sections["Next"].path == ["Google Ads", "Alcohol", "Next"]
    assert sections["Next"].url == "https://g.test/1#9"
    assert sections["Next"].text == "Three"


def test_rules_right_after_table_of_contents_are_kept():
    sections = parse('<h4>On this page</h4><ul><li><a href="#1">A</a></li></ul><p>No fakes.</p>')
    assert sections["Alcohol"].text == "No fakes."


def test_ban_shown_only_by_icon_becomes_text():
    sections = parse('<p><img alt="red x mark"> Selling <b>fakes</b>.</p>')
    assert sections["Alcohol"].text == "[not allowed] Selling fakes."


def test_nested_list_keeps_order_without_repeats():
    sections = parse("<ul><li>A<blockquote><ul><li>B</li></ul></blockquote></li><li>C</li></ul>")
    assert sections["Alcohol"].text == "- A\n  - B\n- C"


def test_table_row_is_one_line():
    sections = parse(
        "<table><tr><td>Beer<br>Wine</td><td><ul><li>X</li><li>Y</li></ul></td></tr></table>"
    )
    assert sections["Alcohol"].text == "Beer Wine | X; Y"


def test_expandable_title_applies_only_to_its_content():
    sections = parse(
        '<h2>Countries</h2><div><a class="zippy" id="fr">France</a><div>Banned</div></div>'
        "<p>Tail</p>"
    )
    assert sections["France"].path[-2:] == ["Countries", "France"]
    assert sections["France"].text == "Banned"
    assert sections["Countries"].text == "Tail"


def test_help_section_is_dropped():
    assert "Need help?" not in parse("<p>Rule</p><h2>Need help?</h2><p>Contact us</p>")


def test_same_page_under_two_addresses_is_stored_once():
    pages = [make_page("<p>Rule</p>", page_id="1"), make_page("<p>Rule</p>", page_id="2")]
    assert len(build_google(pages)) == 1
