"""Regression tests for the unattended official-source backup."""
from datetime import date, datetime
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('newspaper', Path(__file__).parents[1] / 'scripts/update-pia-newspaper.py')
pia = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pia)


def simple_row(when, title='Adventfenster', url='/advent', venue='Venussaal'):
    return f'<tr><td>{when}</td><td><a href="{url}">{title}</a></td><td>{venue}</td></tr>'


KROPF = '<h2>Heurigen</h2><p>27. Nov. bis 13. Dez. 2026</p><p>täglich ab 14 Uhr</p><p>Mittwoch Ruhetag !!!</p>'
DENK = '<a class="date" href="/calendar">26. Nov. - 8. Dez. 2026, täglich: 15:00 Uhr</a>'


class NewspaperTests(unittest.TestCase):
    def test_calendar_removes_expired_and_distant_events(self):
        html = 'gefundene Veranstaltungen' + ''.join(simple_row(d) for d in ['30.11.2026', '01.12.2026', '08.12.2026', '09.12.2026'])
        events = pia.calendar_events(html, 'Aggsbach Markt', pia.SOURCES['aggsbach'], date(2026, 12, 1))
        self.assertEqual([e['date'] for e in events], ['01.12.2026', '08.12.2026'])

    def test_spitz_layout_preserves_date_time_and_venue(self):
        html = '''gefundene Veranstaltungen<tr><td>
        <span class="va_list_day">2</span>.<span class="va_list_month">Dezember</span>
        <span class="va_list_year">2026</span><span class="va_list_time">17:00 Uhr</span></td><td>
        <span class="va_list_bez"><a href="/advent">Adventfenster</a></span>
        <span class="va_list_veranstaltungsort">Veranstaltungsort<br>Weinberghof</span></td></tr>'''
        events = pia.calendar_events(html, 'Spitz', pia.SOURCES['spitz'], date(2026, 12, 1))
        self.assertEqual(events[0]['date'], '02.12.2026, 17:00 Uhr')
        self.assertEqual(events[0]['note'], 'Weinberghof')
        self.assertEqual(events[0]['url'], 'https://www.spitz-wachau.at/advent')

    def test_changed_layout_and_external_links_are_rejected(self):
        for html in ['unrelated page', 'gefundene Veranstaltungen<table></table>',
                     'gefundene Veranstaltungen' + simple_row('01.12.2026', url='https://example.com/')]:
            with self.subTest(html=html), self.assertRaises(ValueError):
                pia.calendar_events(html, 'Spitz', pia.SOURCES['spitz'], date(2026, 12, 1))

    def test_cancelled_event_is_not_published(self):
        html = 'gefundene Veranstaltungen' + simple_row('01.12.2026', title='Adventfenster abgesagt')
        self.assertEqual(pia.calendar_events(html, 'Spitz', pia.SOURCES['spitz'], date(2026, 12, 1)), [])

    def test_kropf_rest_day_and_expired_opening_period(self):
        self.assertEqual(len(pia.kropf_heurigen(KROPF, date(2026, 12, 1))), 1)
        self.assertEqual(pia.kropf_heurigen(KROPF, date(2026, 12, 2)), [])
        self.assertEqual(pia.kropf_heurigen(KROPF, date(2026, 12, 14)), [])
        with self.assertRaises(ValueError):
            pia.kropf_heurigen(KROPF.replace('Mittwoch Ruhetag', 'unknown'), date(2026, 12, 1))

    def test_denk_period_and_hours_must_be_explicit(self):
        self.assertEqual(pia.denk_heurigen(DENK, date(2026, 12, 2))[0]['hours'], 'Täglich ab 15:00 Uhr laut Heurigenkalender; kurzfristige Änderungen möglich.')
        self.assertEqual(pia.denk_heurigen(DENK, date(2026, 12, 9)), [])
        with self.assertRaises(ValueError):
            pia.denk_heurigen(DENK.replace('täglich', 'manchmal'), date(2026, 12, 2))

    def test_vienna_midnight_and_no_inferred_route_reopening(self):
        sources = {'aggsbach': 'gefundene Veranstaltungen' + simple_row('02.12.2026'),
                   'spitz': 'gefundene Veranstaltungen' + simple_row('02.12.2026'),
                   'kropf': KROPF, 'denk': DENK, 'trail': '<p>Welterbesteig</p>', 'cycle': '<p>Donauradweg</p>'}
        edition = pia.build(sources, datetime.fromisoformat('2026-12-01T23:30:00+00:00'))
        self.assertEqual(edition['editionDate'], '2026-12-02')
        self.assertEqual(edition['editionLabel'], 'Mittwoch, 2. Dezember 2026')
        self.assertEqual([h['name'] for h in edition['heurigen']], ['Weingartlerei Denk Petra'])
        self.assertIn('nicht als aufgehoben', edition['outdoor'][0]['text'])
        self.assertIsInstance(edition['piaTip'], str)

    def test_unrecognized_or_missing_heurigen_does_not_block_edition(self):
        sources = {'aggsbach': 'gefundene Veranstaltungen' + simple_row('02.12.2026'),
                   'spitz': 'gefundene Veranstaltungen' + simple_row('02.12.2026'),
                   'kropf': '<h2>Heurigen</h2><p>Neue Termine folgen.</p>',
                   'denk': DENK, 'trail': '<p>Welterbesteig</p>', 'cycle': '<p>Donauradweg</p>'}
        now = datetime.fromisoformat('2026-12-01T23:30:00+00:00')
        for change in (False, True):
            with self.subTest(missing=change):
                if change:
                    del sources['kropf']
                edition = pia.build(sources, now)
                self.assertEqual(edition['editionDate'], '2026-12-02')
                self.assertEqual([h['name'] for h in edition['heurigen']], ['Weingartlerei Denk Petra'])
                self.assertEqual(edition['unverifiedHeurigen'][0]['name'], 'Weinterrasse Kropf')
                self.assertTrue(any('Öffnungszeiten ungeprüft' in item['title'] for item in edition['important']))
                self.assertEqual(len(edition['events']), 2)

    def test_optional_fetch_failure_publishes_verified_remainder(self):
        sources = {'aggsbach': 'gefundene Veranstaltungen' + simple_row('02.12.2026'),
                   'spitz': 'gefundene Veranstaltungen' + simple_row('02.12.2026'),
                   'trail': '<p>Welterbesteig</p>', 'cycle': '<p>Donauradweg</p>'}
        def fetch(item):
            key, url = item
            if key not in sources:
                raise RuntimeError('offline')
            return key, sources[key]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'edition.json'
            with patch.object(pia, 'fetch_source', side_effect=fetch), patch('sys.argv', ['update', '--output', str(output)]):
                pia.main()
            import json
            edition = json.loads(output.read_text())
            self.assertEqual(len(edition['unverifiedHeurigen']), 2)
            self.assertEqual(edition['heurigen'], [])

    def test_failed_source_keeps_existing_file_unchanged(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'edition.json'
            output.write_text('{"editionDate":"2026-11-30"}')
            before = output.read_bytes()
            with patch.object(pia, 'fetch_source', side_effect=RuntimeError('offline')), patch('sys.argv', ['update', '--output', str(output)]):
                with self.assertRaises(RuntimeError):
                    pia.main()
            self.assertEqual(output.read_bytes(), before)


if __name__ == '__main__':
    unittest.main()
