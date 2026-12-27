import asyncio

import gemini_browser as gb


class _Loc:
    def __init__(self, n):
        self.n = n

    async def count(self):
        return self.n


class _Page:
    def __init__(self, url, body, links):
        self.url, self.body, self.links = url, body, links

    async def inner_text(self, _sel):
        return self.body

    def locator(self, _sel):
        return _Loc(self.links)


def _run(*pages):
    return asyncio.run(gb.login_confirmed(list(pages)))


def test_logged_out_gemini_page_is_not_success():
    assert not _run(_Page("https://gemini.google.com/app", "Gemini\n로그인\n무엇이든 물어보세요", 0))


def test_google_signin_page_is_not_success():
    assert not _run(_Page("https://accounts.google.com/signin?continue=https://gemini.google.com", "비밀번호", 0))


def test_account_avatar_confirms_login():
    assert _run(_Page("https://gemini.google.com/app", "새 채팅", 1))


def test_passkey_challenge_after_reload_is_not_persisted(monkeypatch):
    class Probe:
        closed = False

        async def close(self):
            Probe.closed = True

    class Ctx:
        async def new_page(self):
            return Probe()

    async def challenged(_page):
        return False

    monkeypatch.setattr(gb, "is_logged_in", challenged)
    assert not asyncio.run(gb.login_persisted(Ctx()))
    assert Probe.closed
