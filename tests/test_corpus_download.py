import httpx
import pytest

from clear2run.corpus.download import crawl, load_pages
from clear2run.corpus.sources import GOOGLE

SITE = {
    "/adspolicy/answer/6008942": '<a href="/adspolicy/answer/1#a">A</a><a href="/other/2">x</a>',
    "/adspolicy/answer/1": '<a href="/adspolicy/answer/2?hl=ru">B</a>',
    "/adspolicy/answer/2": '<a href="/adspolicy/answer/3">C</a>',
    "/adspolicy/answer/3": "слишком глубоко",
}


@pytest.fixture
def client():
    requests = []

    def handler(request):
        requests.append(request.url.path)
        if request.url.path not in SITE:
            return httpx.Response(404)
        return httpx.Response(200, text=SITE[request.url.path])

    client = httpx.Client(transport=httpx.MockTransport(handler))
    client.requests = requests
    return client


def run(client, folder, **kwargs):
    return crawl(GOOGLE, folder, client, delay=0, log=lambda line: None, **kwargs)


def test_crawl_follows_only_policy_links_up_to_max_depth(client, tmp_path):
    pages = run(client, tmp_path)
    assert [page.page_id for page in pages] == ["6008942", "1", "2"]
    assert pages[2].url == "https://support.google.com/adspolicy/answer/2?hl=en"


def test_second_run_reads_pages_from_disk(client, tmp_path):
    first = run(client, tmp_path)
    count = len(client.requests)
    assert run(client, tmp_path) == first
    assert len(client.requests) == count
    assert sorted(p.page_id for p in load_pages(tmp_path)) == ["1", "2", "6008942"]


def test_refresh_downloads_again(client, tmp_path):
    run(client, tmp_path)
    run(client, tmp_path, refresh=True)
    assert len(client.requests) == 6


def test_missing_page_is_skipped(client, tmp_path, monkeypatch):
    monkeypatch.delitem(SITE, "/adspolicy/answer/1")
    assert [page.page_id for page in run(client, tmp_path)] == ["6008942"]
