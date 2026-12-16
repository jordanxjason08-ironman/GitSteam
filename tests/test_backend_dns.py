import json
import socket
import ssl
import unittest
from unittest.mock import patch

from test_backend_content import backend_module


class PublicDNSCompatibilityTests(unittest.TestCase):
    def test_collection_limits_ports_and_refuses_plaintext_redirects_before_transport(self):
        net = backend_module(self, "net")
        requests = []
        def transport(url, **kwargs):
            requests.append(url)
            return net.Response(302, {"Location":"http://example.org/demo"}, b"", url)
        resolver = lambda host: ["93.184.216.34"]
        client = net.SafeHttpClient(resolver=resolver, transport=transport)
        with self.assertRaises(net.DiscoveryError) as rejected:
            client.request("https://example.org:8443/demo")
        self.assertEqual(rejected.exception.code, "web_port")
        self.assertEqual(requests, [])
        with self.assertRaises(net.DiscoveryError) as rejected:
            client.request("https://example.org/demo")
        self.assertEqual(rejected.exception.code, "redirect_insecure")
        self.assertEqual(requests, ["https://example.org/demo"])
        model = net.SafeHttpClient(model_endpoint=True, resolver=resolver, transport=transport)
        self.assertEqual(model.validate_url("https://example.org:8443/model")[2], 8443)
        with self.assertRaises(net.DiscoveryError) as rejected:
            model.validate_url("http://example.org/model")
        self.assertEqual(rejected.exception.code, "model_https")

    def test_fake_ip_dns_uses_verified_public_dns_and_pins_public_destination(self):
        net = backend_module(self, "net")
        lookups, requests = [], []
        def lookup(host, provider):
            lookups.append(host)
            return {"addresses": ["140.82.113.5"], "ttl": 60}
        def transport(url, **kwargs):
            requests.append(kwargs["resolved"])
            return net.Response(200, {}, b"{}", url)
        self.assertTrue(hasattr(net, "PublicDNSResolver"), "Fake-IP needs an authenticated public resolver")
        resolver = net.PublicDNSResolver(system_resolver=lambda host: ["198.18.0.191", "::ffff:0:c612:bf"], doh_lookup=lookup)
        client = net.SafeHttpClient(resolver=resolver, transport=transport)
        self.assertEqual(client.request("https://api.github.com/repos/o/r").status, 200)
        self.assertEqual(lookups, ["api.github.com"])
        self.assertEqual(requests[0][1], ["140.82.113.5"])
        self.assertEqual(requests[0][0].hostname, "api.github.com")

    def test_ipv6_mapped_translated_nat64_and_6to4_cannot_hide_private_addresses(self):
        net = backend_module(self, "net")
        values = ["::ffff:127.0.0.1", "::ffff:0:7f00:1", "::ffff:0:a00:1", "::ffff:0:c612:bf", "64:ff9b::7f00:1", "64:ff9b::c612:bf", "2002:7f00:1::", "::10.1.2.3"]
        for address in values:
            with self.subTest(address=address):
                client = net.SafeHttpClient(resolver=lambda host: [address])
                with self.assertRaises(Exception) as caught:
                    client.validate_url("http://[" + address + "]/")
                self.assertEqual(caught.exception.code, "unsafe_url")

    def test_rfc1918_or_mixed_private_dns_is_never_overridden_by_public_dns(self):
        net = backend_module(self, "net")
        self.assertTrue(hasattr(net, "PublicDNSResolver"), "Only Fake-IP may use public DNS recovery")
        lookups = []
        for addresses in [["10.2.3.4"], ["198.18.0.191", "10.2.3.4"], ["127.0.0.1"], ["::ffff:0:a00:1"]]:
            resolver = net.PublicDNSResolver(system_resolver=lambda host: addresses, doh_lookup=lambda *args: lookups.append(args))
            with self.assertRaises(Exception):
                net.SafeHttpClient(resolver=resolver).validate_url("https://private.example/")
        self.assertEqual(lookups, [])

    def test_provider_failure_tries_one_alternate_then_caches_only_valid_public_answer(self):
        net = backend_module(self, "net")
        self.assertTrue(hasattr(net, "PublicDNSResolver"), "DoH must have bounded alternate resolution")
        calls, clock = [], [100.0]
        def lookup(host, provider):
            calls.append(provider)
            if len(calls) % 2:
                raise socket.timeout()
            return {"addresses": ["140.82.113.5"], "ttl": 30}
        resolver = net.PublicDNSResolver(system_resolver=lambda host: ["198.18.0.191"], doh_lookup=lookup, clock=lambda: clock[0])
        self.assertEqual(resolver("api.github.com"), ["140.82.113.5"])
        self.assertEqual(resolver("api.github.com"), ["140.82.113.5"])
        self.assertEqual(len(calls), 2)
        clock[0] += 31
        self.assertEqual(resolver("api.github.com"), ["140.82.113.5"])
        self.assertEqual(len(calls), 4)

    def test_all_dns_providers_failing_stops_request_with_proxy_specific_error(self):
        net = backend_module(self, "net")
        self.assertTrue(hasattr(net, "PublicDNSResolver"), "DNS provider failure must fail closed")
        calls, sent = [], []
        def lookup(host, provider):
            calls.append(provider)
            raise socket.timeout()
        resolver = net.PublicDNSResolver(system_resolver=lambda host: ["198.18.0.191"], doh_lookup=lookup)
        client = net.SafeHttpClient(resolver=resolver, transport=lambda *args, **kwargs: sent.append(args))
        with self.assertRaises(Exception) as caught:
            client.request("https://api.github.com/repos/o/r")
        self.assertEqual(len(calls), 2)
        self.assertEqual(sent, [])
        self.assertEqual(caught.exception.code, "proxy_dns_unavailable")
        self.assertIn("代理", caught.exception.message)
        self.assertIn("DNS", caught.exception.action)

    def test_dns_provider_cannot_authorize_fake_private_or_invalid_addresses(self):
        net = backend_module(self, "net")
        self.assertTrue(hasattr(net, "PublicDNSResolver"), "DoH answers must be revalidated")
        for address in ["198.18.0.191", "127.0.0.1", "10.1.2.3", "::ffff:0:a00:1", "not-an-ip"]:
            resolver = net.PublicDNSResolver(system_resolver=lambda host: ["198.18.0.191"], doh_lookup=lambda host, provider: {"addresses": [address], "ttl": 60})
            with self.subTest(address=address), self.assertRaises(Exception) as caught:
                net.SafeHttpClient(resolver=resolver).validate_url("https://public.example/")
            self.assertEqual(caught.exception.code, "proxy_dns_unavailable")

    def test_doh_bootstrap_uses_fixed_public_ip_tls_hostname_and_bounded_json(self):
        net = backend_module(self, "net")
        self.assertTrue(hasattr(net, "query_public_dns"), "DoH bootstrap must avoid system Fake-IP DNS")
        instances = []
        document = {"Status": 0, "Question": [{"name": "api.github.com.", "type": 1}],
                    "Answer": [{"name": "api.github.com.", "type": 1, "TTL": 60, "data": "140.82.113.5"}]}
        class Reply:
            status = 200
            def getheader(self, key, default=None):
                return {"content-type": "application/dns-json"}.get(key.lower(), default)
            def read(self, amount):
                return json.dumps(document).encode()[:amount]
        class Connection:
            def __init__(self, host, port, timeout, context):
                self.host, self.context, self.timeout = host, context, timeout
                instances.append(self)
            def request(self, method, path, headers):
                self.method, self.path, self.headers = method, path, headers
                self._create_connection((self.host, 443), self.timeout)
            def getresponse(self):
                return Reply()
            def close(self):
                pass
        with patch.object(net.http.client, "HTTPSConnection", Connection), patch.object(net.socket, "create_connection") as connect:
            result = net.query_public_dns("api.github.com", net.DOH_PROVIDERS[0])
        self.assertEqual(result["addresses"], ["140.82.113.5"])
        self.assertEqual(connect.call_args.args[0], ("1.1.1.1", 443))
        self.assertEqual(instances[0].host, "cloudflare-dns.com")
        self.assertTrue(instances[0].context.check_hostname)
        self.assertEqual(instances[0].context.verify_mode, ssl.CERT_REQUIRED)
        self.assertLessEqual(instances[0].timeout, 4)
        self.assertIn("name=api.github.com", instances[0].path)
        self.assertNotIn("Authorization", instances[0].headers)


if __name__ == "__main__":
    unittest.main()
