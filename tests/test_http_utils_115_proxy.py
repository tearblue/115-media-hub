import os
import unittest
from unittest.mock import patch
from urllib.request import Request

from app.http_utils import open_http_request, proxy_for_115_url, requests_115_proxy_options


class Test115Proxy(unittest.TestCase):
    @patch.dict(os.environ, {"MH_115_PROXY": "http://proxy:18085"})
    def test_scope(self):
        for url in ("https://115.com/", "https://proapi.115.com/",
                    "https://115cdn.com/", "https://cdn.115cdn.com:443/"):
            self.assertEqual(proxy_for_115_url(url), "http://proxy:18085")
        for url in ("http://115.com", "https://115.com:8443",
                    "https://115.com.example.org", "https://not115.com",
                    "https://api.themoviedb.org", "https://oss-cn-shenzhen.aliyuncs.com"):
            self.assertEqual(proxy_for_115_url(url), "")
        self.assertEqual(
            requests_115_proxy_options("https://bucket.oss-cn-shenzhen.aliyuncs.com", oss=True),
            {"proxies": {"https": "http://proxy:18085"}},
        )

    @patch.dict(os.environ, {"MH_115_PROXY": "http://proxy:18085"})
    @patch("app.http_utils.build_http_opener")
    @patch("app.http_utils.urllib.request.urlopen")
    def test_urllib_selects_egress(self, direct, build_opener):
        request = Request("https://proapi.115.com/")
        open_http_request(request, timeout=15)
        build_opener.assert_called_once_with("http://proxy:18085")
        build_opener.return_value.open.assert_called_once_with(request, timeout=15)
        direct.assert_not_called()

        request = Request("https://example.org/")
        open_http_request(request, timeout=15)
        direct.assert_called_once_with(request, timeout=15)
