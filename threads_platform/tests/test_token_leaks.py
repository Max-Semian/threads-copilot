import functools
import io
import logging
import unittest
from datetime import datetime, timedelta
from unittest import mock

import httpx

from config import settings
from services.ads_manager import AdsManager
from services.token_manager import TokenManager

FAKE_TOKEN = "fake-secret-token"
FAKE_SECRET = "fake-client-secret"


def bad_request(request):
    return httpx.Response(400, json={"error": {"message": "Bad request"}})


class HttpxLoggingTest(unittest.TestCase):
    def test_request_urls_are_not_logged(self):
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        root = logging.getLogger()
        self.addCleanup(root.setLevel, root.level)
        self.addCleanup(root.removeHandler, handler)
        root.addHandler(handler)
        root.setLevel(logging.INFO)

        with httpx.Client(transport=httpx.MockTransport(bad_request)) as client:
            client.get("https://graph.example/me", params={"access_token": FAKE_TOKEN})
        logging.getLogger("httpx").warning("capture works")

        self.assertIn("capture works", output.getvalue())
        self.assertNotIn(FAKE_TOKEN, output.getvalue())


class TokenManagerErrorTest(unittest.TestCase):
    def setUp(self):
        client = httpx.Client(transport=httpx.MockTransport(bad_request))
        self.addCleanup(client.close)
        for patcher in (
            mock.patch("services.token_manager.httpx.get", client.get),
            mock.patch("services.token_manager.httpx.post", client.post),
            mock.patch.object(settings, "threads_app_secret", FAKE_SECRET),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.db = mock.Mock()
        self.manager = TokenManager(self.db)

    def assert_clean_error(self, call):
        with self.assertRaises(httpx.HTTPStatusError) as raised:
            call(FAKE_TOKEN)
        message = str(raised.exception)
        self.assertIn("400", message)
        self.assertNotIn(FAKE_TOKEN, message)
        self.assertNotIn(FAKE_SECRET, message)

    def test_refresh_token_error(self):
        self.assert_clean_error(self.manager.refresh_token)

    def test_exchange_for_long_lived_error(self):
        self.assert_clean_error(self.manager.exchange_for_long_lived)

    def test_failed_refresh_is_logged_without_token(self):
        record = mock.Mock(
            threads_access_token=FAKE_TOKEN,
            expires_at=datetime.utcnow() + timedelta(days=1),
        )
        self.db.query.return_value.filter.return_value.first.return_value = record
        with self.assertLogs("services.token_manager") as logs:
            self.assertEqual(self.manager.check_and_refresh(), FAKE_TOKEN)
        output = "\n".join(logs.output)
        self.assertIn("Token refresh failed", output)
        self.assertNotIn(FAKE_TOKEN, output)


class AdsManagerErrorTest(unittest.TestCase):
    def setUp(self):
        client_class = functools.partial(httpx.Client, transport=httpx.MockTransport(bad_request))
        with mock.patch.object(settings, "meta_access_token", FAKE_TOKEN), \
                mock.patch("services.ads_manager.httpx.Client", client_class):
            self.manager = AdsManager(mock.Mock())
        self.addCleanup(self.manager.close)

    def test_errors_do_not_contain_token(self):
        for method in (self.manager._get, self.manager._post, self.manager._delete):
            with self.subTest(method.__name__):
                with self.assertRaises(httpx.HTTPStatusError) as raised:
                    method("123")
                self.assertNotIn(FAKE_TOKEN, str(raised.exception))
