import unittest

from gemini_browser import login_state_from_page


class GeminiAuthGuardTests(unittest.TestCase):
    def test_accepts_logged_in_gemini_page(self):
        self.assertTrue(login_state_from_page("https://gemini.google.com/app", "새 채팅\n무엇이든 물어보세요"))

    def test_rejects_google_login_redirect(self):
        self.assertFalse(login_state_from_page("https://accounts.google.com/v3/signin", "Google 로그인"))

    def test_rejects_expired_session_banner(self):
        self.assertFalse(login_state_from_page("https://gemini.google.com/app", "활동을 저장하려면 로그인\n새 채팅"))

    def test_rejects_blank_or_error_page(self):
        self.assertFalse(login_state_from_page("https://gemini.google.com/app", "일시적인 오류가 발생했습니다"))

    def test_accepts_redesigned_home_with_account_link(self):
        # 2026-10-26 실제 본문: '새 채팅'은 아이콘 aria-label로만 존재
        body = "search\n무엇을 도와드릴까요?\nPro\n채팅\n작업\n앱 설치"
        self.assertFalse(login_state_from_page("https://gemini.google.com/app", body))
        self.assertTrue(login_state_from_page("https://gemini.google.com/app", body, account_link=True))

    def test_account_link_does_not_override_sign_in_banner(self):
        self.assertFalse(login_state_from_page("https://gemini.google.com/app", "로그인\n무엇을 도와드릴까요?", account_link=True))


if __name__ == "__main__":
    unittest.main()
