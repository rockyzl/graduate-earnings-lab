import copy
import http.client
import json
import re
import threading
import unittest
from unittest.mock import patch

import api
from earnings import AMOUNTS, REFERENCE, build_index, lookup, payload, read_sources, verified_json
from fixture import EXPECTED, MISSING, SOURCES, render_fixture
from lab import SQL, csv_results, sqlite_results


PUBLISHED = ("IL", "11", "2016")
UNAVAILABLE = ("IL", "11", "2019")
SUPPRESSED = ("CO", "10", "2016")
MISSING_KEY = ("CO", "99", "2016")


class EarningsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = list(read_sources())
        cls.index = build_index(cls.sources)
        cls.audit = csv_results(REFERENCE / "audit-425.csv", audit=True)

    def test_all_source_rows_match_audit(self):
        self.assertEqual(sum(len(rows) for _, rows in self.sources), 74524)
        self.assertEqual(len(self.audit), 425)
        self.assertEqual(self.index, self.audit)
        self.assertEqual(sqlite_results(self.sources), self.audit)

    def test_all_explanations_use_only_audited_currency_values(self):
        for key, audited in self.audit.items():
            with self.subTest(key=key):
                result = lookup(self.index, key)
                candidate = payload(result)
                returned = json.loads(verified_json(candidate, self.index, key))
                explanation = returned["explanation"]
                amounts = [int(value.replace(",", "")) for value in re.findall(r"\$([0-9,]+)", explanation)]
                if audited.status == "published":
                    self.assertEqual(amounts, [audited.y5_p50_earnings, audited.y5_p25_earnings, audited.y5_p75_earnings])
                    self.assertEqual(re.findall(r"[0-9][0-9,]*", explanation)[-1], "2023")
                else:
                    self.assertIsNone(re.search(r"[0-9$]", explanation))
                for name in AMOUNTS:
                    self.assertEqual(returned["result"][name], getattr(audited, name))

    def test_injected_text_or_structured_figures_are_rejected(self):
        original = payload(lookup(self.index, PUBLISHED))
        for name in AMOUNTS:
            with self.subTest(field=name):
                candidate = copy.deepcopy(original)
                candidate["result"][name] += 1
                with self.assertRaises(ValueError):
                    verified_json(candidate, self.index, PUBLISHED)
        for text in (
            original["explanation"].replace("104,778", "104,779"),
            original["explanation"] + " Guaranteed individual pay: $104,778.",
            original["explanation"] + " This degree causes higher earnings.",
        ):
            with self.assertRaises(ValueError):
                verified_json(original | {"explanation": text}, self.index, PUBLISHED)

    def test_refused_records_reject_injected_figures(self):
        for key in (UNAVAILABLE, SUPPRESSED, MISSING_KEY):
            candidate = payload(lookup(self.index, key))
            candidate["result"][AMOUNTS[1]] = 123
            with self.assertRaises(ValueError):
                verified_json(candidate, self.index, key)

    def test_google_sql_fixture_is_current_and_matches_local_execution(self):
        self.assertEqual((SQL / "fixture.sql").read_text(encoding="utf-8"), render_fixture())
        expected = {(row.state, row.cipcode, row.grad_cohort): row for row in EXPECTED}
        self.assertEqual(build_index(SOURCES), expected)
        self.assertEqual(sqlite_results(SOURCES), expected)
        for row in (*EXPECTED, MISSING):
            key = (row.state, row.cipcode, row.grad_cohort)
            self.assertEqual(sqlite_results(SOURCES, key), {key: row})


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = build_index(read_sources())
        cls.server = api.LoopbackServer(0, cls.index)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)

    def request(self, method, path, headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            connection.request(method, path, headers=headers or {})
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), json.loads(response.read())
        finally:
            connection.close()

    def get(self, key):
        state, cipcode, cohort = key
        return self.request("GET", f"/v1/earnings?state={state}&cipcode={cipcode}&grad_cohort={cohort}")

    def test_published_and_refusal_responses(self):
        for key, code, status in (
            (PUBLISHED, 200, "published"), (UNAVAILABLE, 200, "unavailable"),
            (SUPPRESSED, 200, "suppressed"), (MISSING_KEY, 404, "not_found"),
        ):
            with self.subTest(key=key):
                actual_code, headers, body = self.get(key)
                self.assertEqual(actual_code, code)
                self.assertEqual(body["result"]["status"], status)
                self.assertEqual(headers["Cache-Control"], "no-store")
                self.assertEqual(headers["Cross-Origin-Resource-Policy"], "same-origin")
                self.assertNotIn("Access-Control-Allow-Origin", headers)
                actual_amounts = [body["result"][name] for name in AMOUNTS]
                expected_amounts = [74812, 104778, 150048] if status == "published" else [None] * 3
                self.assertEqual(actual_amounts, expected_amounts)

    def test_invalid_and_duplicate_codes_rejected(self):
        for query in (
            "state=IL&state=CO&grad_cohort=2016", "state=IL&cipcode=1&grad_cohort=2016",
            "state=XX&cipcode=11&grad_cohort=2016", "state=IL&cipcode=11&grad_cohort=0000",
            "state=IL&cipcode=%27%20OR%201&grad_cohort=2016", "state=IL&cipcode=11&grad_cohort=2016&extra=1",
        ):
            with self.subTest(query=query):
                code, _, body = self.request("GET", f"/v1/earnings?{query}")
                self.assertEqual(code, 400)
                self.assertEqual(body, {"error": "Bad Request"})

    def test_loopback_and_read_only(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        path = "/v1/earnings?state=IL&cipcode=11&grad_cohort=2016"
        for headers in ({"Host": "outside.test"}, {"Transfer-Encoding": "chunked"}, {"Content-Length": "1"}):
            self.assertEqual(self.request("GET", path, headers)[0], 400)
        self.assertEqual(self.request("POST", path)[0], 501)
        self.assertEqual(self.request("GET", "/unrecognized")[0], 404)

    def test_wrong_amount_never_leaves_api(self):
        candidate = payload(lookup(self.index, PUBLISHED))
        candidate["result"]["y5_p50_earnings"] = 104779
        with patch("api.payload", return_value=candidate):
            code, _, body = self.get(PUBLISHED)
        self.assertEqual(code, 500)
        self.assertEqual(body, {"error": "Internal Server Error"})

    def test_wrong_explanation_never_leaves_api(self):
        corrupted = payload(lookup(self.index, PUBLISHED))["explanation"].replace("104,778", "104,779")
        with patch("earnings.explain", return_value=corrupted):
            code, _, body = self.get(PUBLISHED)
        self.assertEqual(code, 500)
        self.assertEqual(body, {"error": "Internal Server Error"})
