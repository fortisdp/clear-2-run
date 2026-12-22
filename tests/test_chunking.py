from clear2run.chunking import count_tokens, make_chunks, split_text
from clear2run.corpus.clean import Section


def make_section(text, *path):
    return Section("google", ["Google Ads", *path], text, "https://g.test/1", "2026-12-22", "hash")


def test_short_section_stays_whole_and_search_text_has_headings():
    [chunk] = make_chunks([make_section("No fakes.", "Counterfeit goods", "Overview")])
    assert chunk.id == "google/counterfeit-goods/overview#1"
    assert chunk.text == "No fakes."
    assert chunk.search_text == "Google Ads › Counterfeit goods › Overview\nNo fakes."


def test_same_headings_get_different_ids():
    chunks = make_chunks([make_section("One", "Alcohol"), make_section("Two", "Alcohol")])
    assert [chunk.id for chunk in chunks] == ["google/alcohol#1", "google/alcohol-2#1"]


def test_instructions_without_rules_are_skipped():
    steps = make_section("Click Appeal.", "Alcohol", "Options to fix", "Appeal policy decision")
    certificate = make_section("You must be certified.", "Alcohol", "Apply for certification")
    assert [chunk.path[-1] for chunk in make_chunks([steps, certificate])] == [
        "Apply for certification"
    ]


def test_every_line_survives_and_chunks_fit_the_limit():
    lines = [f"- Rule number {number} about something" for number in range(50)]
    chunks = split_text("\n".join(lines), max_tokens=100)
    assert "\n".join(chunks).split("\n") == lines
    assert all(count_tokens(chunk) <= 100 for chunk in chunks)
    assert count_tokens(chunks[-1]) > 50


def test_list_continues_under_its_lead_phrase():
    lines = ["Ads can't promote:", "- Weapons, including:", "  - Firearms", "  - Pepper spray"]
    first, second = split_text("\n".join(lines), max_tokens=15)
    assert first == "Ads can't promote:\n- Weapons, including:\n  - Firearms"
    assert second == "Ads can't promote:\n- Weapons, including:\n  - Pepper spray"


def test_examples_keep_the_rule_they_belong_to():
    text = "[not allowed] Hacking\nExamples:\n- Stealing cable\n- Radar jammers"
    first, second = split_text(text, max_tokens=14)
    assert first == "[not allowed] Hacking\nExamples:\n- Stealing cable"
    assert second == "[not allowed] Hacking\nExamples:\n- Radar jammers"


def test_lead_phrase_moves_to_its_list():
    text = "Some long introduction here.\nAds can't promote:\n- Firearms and ammunition"
    assert split_text(text, max_tokens=12) == [
        "Some long introduction here.",
        "Ads can't promote:\n- Firearms and ammunition",
    ]


def test_table_header_is_repeated():
    text = "Country | Allowed\nJapan | Lotteries\nKenya | Nothing"
    assert split_text(text, max_tokens=10) == [
        "Country | Allowed\nJapan | Lotteries",
        "Country | Allowed\nKenya | Nothing",
    ]
