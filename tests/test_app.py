import tempfile
import unittest
from pathlib import Path

import app as webapp


class QurylysWebTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db_path = webapp.DB_PATH
        webapp.DB_PATH = Path(self.temp.name) / 'test.db'
        webapp.init_db()
        webapp.app.config.update(TESTING=True)
        self.client = webapp.app.test_client()

    def tearDown(self):
        webapp.DB_PATH = self.old_db_path
        self.temp.cleanup()

    def test_all_pages_and_favicon_load(self):
        for path in ('/', '/objects', '/works', '/materials', '/team', '/reports', '/export', '/static/favicon.svg'):
            with self.subTest(path=path):
                response = self.client.get(path, follow_redirects=True)
                self.assertEqual(response.status_code, 200)
                response.close()

    def test_create_search_and_change_object_status(self):
        response = self.client.post('/objects', data={
            'name': 'Сынақ нысаны', 'address': 'Астана', 'customer_id': '1',
            'object_type': 'әлеуметтік', 'budget': '1000000', 'start_date': '2026-11-20',
        })
        self.assertEqual(response.status_code, 302)
        result = self.client.get('/objects?q=Сынақ+нысаны')
        self.assertIn('Сынақ нысаны'.encode(), result.data)

        with webapp.app.app_context():
            row = webapp.get_db().execute("SELECT id FROM objects WHERE name=?", ('Сынақ нысаны',)).fetchone()
            object_id = row['id']
        response = self.client.post(f'/status/{object_id}', data={'status': 'жүргізілуде'})
        self.assertEqual(response.status_code, 302)
        with webapp.app.app_context():
            status = webapp.get_db().execute('SELECT status FROM objects WHERE id=?', (object_id,)).fetchone()['status']
        self.assertEqual(status, 'жүргізілуде')

    def test_invalid_budget_and_dates_are_rejected(self):
        for budget, start, end in (
            ('-10', '2026-11-20', ''), ('inf', '2026-11-20', ''),
            ('1000', '2026-11-20', '2026-11-19'), ('1000', 'bad-date', ''),
        ):
            response = self.client.post('/objects', data={
                'name': 'Жарамсыз нысан', 'address': 'Астана', 'customer_id': '1',
                'object_type': 'әлеуметтік', 'budget': budget, 'start_date': start, 'plan_end_date': end,
            })
            self.assertEqual(response.status_code, 200)
        with webapp.app.app_context():
            count = webapp.get_db().execute("SELECT COUNT(*) FROM objects WHERE name='Жарамсыз нысан'").fetchone()[0]
        self.assertEqual(count, 0)

    def test_csv_is_utf8_and_has_correct_content_type(self):
        response = self.client.get('/export')
        self.assertTrue(response.data.startswith(b'\xef\xbb\xbf'))
        self.assertEqual(response.content_type, 'text/csv; charset=utf-8')
        self.assertIn('Нысан'.encode(), response.data)

    def test_work_entry_and_object_filter(self):
        response = self.client.post('/works', data={
            'object_id': '1', 'work_type_id': '1', 'employee_id': '1',
            'work_date': '2026-11-20', 'volume': '12.5',
        })
        self.assertEqual(response.status_code, 302)
        filtered = self.client.get('/works?object_id=1')
        self.assertIn('12.5'.encode(), filtered.data)
        body = filtered.data.split(b'<tbody>', 1)[1].split(b'</tbody>', 1)[0]
        self.assertNotIn('№12 балабақша'.encode(), body)

    def test_material_usage_checks_stock_and_updates_balance(self):
        with webapp.app.app_context():
            before = webapp.get_db().execute('SELECT stock FROM materials WHERE id=1').fetchone()['stock']
        response = self.client.post('/materials/use', data={
            'object_id': '1', 'material_id': '1', 'quantity': '2.5', 'usage_date': '2026-11-20',
        })
        self.assertEqual(response.status_code, 302)
        with webapp.app.app_context():
            after = webapp.get_db().execute('SELECT stock FROM materials WHERE id=1').fetchone()['stock']
        self.assertEqual(after, before - 2.5)

        self.client.post('/materials/use', data={
            'object_id': '1', 'material_id': '3', 'quantity': '999', 'usage_date': '2026-11-20',
        })
        with webapp.app.app_context():
            stock = webapp.get_db().execute('SELECT stock FROM materials WHERE id=3').fetchone()['stock']
        self.assertEqual(stock, 2)

    def test_object_edit_delete_and_report_variants(self):
        with webapp.app.app_context():
            object_id = webapp.get_db().execute('SELECT id FROM objects LIMIT 1').fetchone()['id']
        response = self.client.post('/objects/edit', data={
            'object_id': str(object_id), 'name': 'Өзгертілген нысан', 'address': 'Астана',
            'object_type': 'тұрғын үй', 'customer_id': '1', 'start_date': '2026-01-01',
            'plan_end_date': '2026-12-31', 'budget': '5000000', 'status': 'жүргізілуде',
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get('/objects?q=Өзгертілген').status_code, 200)
        for report_type in ('projects', 'statuses', 'customers', 'foremen', 'works', 'materials'):
            with self.subTest(report_type=report_type):
                self.assertEqual(self.client.get(f'/reports?type={report_type}').status_code, 200)
        response = self.client.post('/objects/delete', data={'object_id': str(object_id)})
        self.assertEqual(response.status_code, 302)
        with webapp.app.app_context():
            self.assertIsNone(webapp.get_db().execute('SELECT id FROM objects WHERE id=?',(object_id,)).fetchone())


if __name__ == '__main__':
    unittest.main()
