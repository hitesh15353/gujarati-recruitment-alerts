import tempfile
import unittest
from pathlib import Path

from alerts import (AHMEDABAD_URL, UPSC_URL, DEMO_SOURCE, DEMO_XML,
                    canonical, collect, parse_feed, parse_listing, save_state)

class AlertsTest(unittest.TestCase):
    def test_dedupes_across_entries_and_runs(self):
        seen = set()
        fetcher = lambda _: (DEMO_XML.encode(), DEMO_SOURCE['feed'])
        first, failures = collect([DEMO_SOURCE, DEMO_SOURCE], seen, fetcher)
        self.assertEqual(failures, [])
        self.assertEqual(len(first), 1)
        self.assertEqual(collect([DEMO_SOURCE], seen, fetcher), ([], []))

    def test_atom_filters_titles_and_unofficial_links(self):
        raw = '''<feed xmlns="http://www.w3.org/2005/Atom">
        <entry><title>ગુજરાત ભરતી</title><link href="/notice?id=1"/></entry>
        <entry><title>Exam result</title><link href="/results"/></entry>
        <entry><title>બીજી ભરતી</title><link href="https://example.com/job"/></entry>
        </feed>'''
        items = parse_feed(raw.encode(), DEMO_SOURCE)
        self.assertEqual([(i['title'], i['url']) for i in items],
                         [('ગુજરાત ભરતી', 'https://ojas.gujarat.gov.in/notice?id=1')])

    def test_rejects_untrusted_host_and_non_feed(self):
        with self.assertRaises(ValueError):
            canonical('https://ojas.gujarat.gov.in.example.com/job')
        with self.assertRaises(ValueError):
            parse_feed(b'<html></html>', DEMO_SOURCE)
        with self.assertRaises(ValueError):
            parse_feed(b'<!DOCTYPE x [<!ENTITY foo "foo">]><rss/>', DEMO_SOURCE)

    def test_tracks_source_failure_without_losing_good_notice(self):
        def fetcher(url):
            if url.endswith('down'):
                raise OSError('offline')
            return DEMO_XML.encode(), url
        unavailable = {'name': 'Unavailable', 'feed': 'https://ojas.gujarat.gov.in/down'}
        notices, failures = collect([DEMO_SOURCE, unavailable], set(), fetcher)
        self.assertEqual(len(notices), 1)
        self.assertEqual(len(failures), 1)

    def test_upsc_listing_preserves_distinct_advertisements(self):
        raw = b'''<table><tr><th>Advertisement Number</th><th>Date of Upload</th></tr>
        <tr><td>Advertisement No. - 14 - 2026</td><td>27/11/2026</td></tr>
        <tr><td>Advertisement No. - 13 - 2026</td><td>13/11/2026</td></tr></table>'''
        spec = {'name': 'UPSC', 'feed': UPSC_URL, 'format': 'upsc'}
        data, errors = collect([spec], set(), lambda _: (raw, UPSC_URL))
        self.assertEqual(errors, [])
        self.assertEqual(len(data), 2)
        self.assertEqual(data[0]['published'], '27/11/2026')
        self.assertEqual(data[0]['url'], data[1]['url'])

    def test_ahmedabad_explicit_empty_listing_and_reject_unknown(self):
        spec = {'name': 'Ahmedabad', 'feed': AHMEDABAD_URL, 'format': 'ahmedabad'}
        empty = b'<h1>Recruitment</h1><p>Sorry, no notice matched this category.</p>'
        self.assertEqual(parse_listing(empty, spec, AHMEDABAD_URL), [])
        with self.assertRaises(ValueError):
            parse_listing(b'<h1>Service unavailable</h1>', spec, AHMEDABAD_URL)

    def test_ahmedabad_uses_official_notice_link(self):
        spec = {'name': 'Ahmedabad', 'feed': AHMEDABAD_URL, 'format': 'ahmedabad'}
        raw = b'''<table><tr><th>Title</th><th>Description</th></tr>
          <tr><td>Recruitment notice</td><td><a href="/notice/example/">View</a></td></tr></table>'''
        got = parse_listing(raw, spec, AHMEDABAD_URL)
        self.assertEqual(got[0]['url'], 'https://ahmedabad.nic.in/notice/example/')

    def test_persists_state(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / 'sub' / 'state.json'
            save_state(state, {'https://ojas.gujarat.gov.in/?example=1'})
            self.assertIn('example=1', state.read_text())

if __name__ == '__main__':
    unittest.main()
