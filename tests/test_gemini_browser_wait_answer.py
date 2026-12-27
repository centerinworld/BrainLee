import asyncio

import gemini_browser


class _Locator:
    def __init__(self, texts=(), count=None):
        self.texts = list(texts)
        self._count = len(self.texts) if count is None else count

    async def count(self):
        return self._count

    async def all_inner_texts(self):
        return self.texts

    async def inner_text(self):
        return self.texts[-1] if self.texts else ""


class _Page:
    def __init__(self, responses, busy=False):
        self.responses = list(responses)
        self.response_index = 0
        self.last_response = ""
        self.busy = busy

    async def wait_for_timeout(self, _milliseconds):
        return None

    def locator(self, selector):
        if selector == 'model-response':
            if self.response_index < len(self.responses):
                self.last_response = self.responses[self.response_index]
                self.response_index += 1
            return _Locator([self.last_response] if self.last_response else [], count=1 if self.last_response else 0)
        return _Locator([], count=0)

    def get_by_role(self, role, name):
        return _Locator([], count=1 if self.busy else 0)


def test_wait_answer_does_not_return_stable_analyzing_status():
    page = _Page([
        "Analyzing the securities report details on energy reserves",
        "Analyzing the securities report details on energy reserves",
        "Analyzing the securities report details on energy reserves",
        "[요약]\n대상과 핵심 주장입니다.",
        "[요약]\n대상과 핵심 주장입니다.",
        "[요약]\n대상과 핵심 주장입니다.",
    ])
    result = asyncio.run(gemini_browser.wait_answer(page, timeout_sec=1))
    assert result.startswith("[요약]")
