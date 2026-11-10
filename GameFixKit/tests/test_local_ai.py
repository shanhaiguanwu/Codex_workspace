import contextlib
import base64
import copy
import http.client
import http.server
import io
import json
import logging
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from gamefixkit import core, local_ai, preferences, repair
from test_details import full_record
from test_media import png


def result_fixture():
    return {"recommendation": "uncertain", "reason": "缺少维修历史，需要向卖家确认。", "risk_tags": ["维修历史待确认"],
            "checks": [{"criterion": "型号", "verdict": "pass", "evidence": "标题描述"}], "questions": ["是否维修过？"]}


def response_fixture(result=None):
    return {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(result_fixture() if result is None else result, ensure_ascii=False)}}]}


class LocalSettingsTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory(prefix="gamefixkit-local-settings-"))
        self.home = Path(directory) / "home"
        self.enterContext(patch.dict(os.environ, {"GAMEFIX_HOME": str(self.home)}))
        self.enterContext(patch.object(core, 'get_logger', return_value=logging.getLogger('tests.local_ai')))

    def values(self, **changes):
        return {**local_ai.DEFAULTS, "model": "fixture-model", **changes}

    def test_defaults_and_dry_run_are_zero_write(self):
        self.assertEqual(local_ai.load_settings(), local_ai.DEFAULTS)
        self.assertEqual(local_ai.save_settings(self.values(), dry_run=True), 0)
        self.assertFalse(self.home.exists())

    def test_config_is_independent_and_recorded_before_visible(self):
        original_preferences = preferences.load()
        first = local_ai.save_settings(self.values())
        self.assertGreater(first, 0)
        self.assertEqual(local_ai.save_settings(self.values()), 0)
        self.assertEqual(local_ai.load_settings(), self.values())

        self.assertEqual(preferences.load(), original_preferences)
        store = core.BackupStore(read_only=True)
        try:
            entry = store.get(first)
            self.assertEqual(entry['kind'], 'local_ai_settings')
            self.assertEqual(entry['before'], local_ai.DEFAULTS)
            self.assertEqual(entry['after'], self.values())
        finally:
            store.close()
        with patch.object(repair.Executor, '_record', side_effect=sqlite3.OperationalError('fixture')):
            with self.assertRaises(sqlite3.OperationalError):
                local_ai.save_settings(self.values(model='other'))
        self.assertEqual(local_ai.load_settings(), self.values())

    def test_saved_config_survives_a_fresh_python_process(self):
        local_ai.save_settings(self.values())
        result = subprocess.run([sys.executable, '-c', 'import json; from gamefixkit import local_ai; print(json.dumps(local_ai.load_settings()))'],
                                capture_output=True, text=True, encoding='utf8', timeout=10,
                                env={**os.environ, 'PYTHONUTF8': '1', 'PYTHONDONTWRITEBYTECODE': '1'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), self.values())

    def test_settings_rollback_restores_previous_config_and_dry_run_writes_nothing(self):
        first = local_ai.save_settings(self.values())
        second = local_ai.save_settings(self.values(model='second'))
        snapshot = core.backup_db_path(create=False).read_bytes()
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(repair.rollback(op_id=second, dry_run=True), 0)
            self.assertEqual(core.backup_db_path(create=False).read_bytes(), snapshot)
            self.assertEqual(local_ai.load_settings()['model'], 'second')
            self.assertEqual(repair.rollback(op_id=first), 1)
            self.assertEqual(repair.rollback(op_id=second), 0)
            self.assertEqual(local_ai.load_settings(), self.values())
            self.assertEqual(repair.rollback(op_id=first), 0)
        self.assertEqual(local_ai.load_settings(), local_ai.DEFAULTS)

    def test_invalid_settings_never_create_storage(self):
        for changes in ({'api_key': 'secret'}, {'timeout': True}, {'timeout': 29}, {'timeout': 601},
                        {'criteria': ''}, {'criteria': '长' * 3001}, {'model': 'm-cloud'}, {'model': 'bad\nname'},
                        {'base_url': 'https://example.com/v1'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                local_ai.save_settings(self.values(**changes))
        self.assertFalse(self.home.exists())

    def test_corrupt_config_and_locked_store_do_not_overwrite_previous_state(self):
        local_ai.save_settings(self.values())
        store = core.BackupStore()
        try:
            store._conn.execute('BEGIN EXCLUSIVE')
            with self.assertRaises(sqlite3.OperationalError):
                local_ai.save_settings(self.values(model='other'))
        finally:
            store.close()
        self.assertEqual(local_ai.load_settings(), self.values())
        store = core.BackupStore()
        try:
            store.add('local_ai_settings', 'text_analysis', after={'model': 'bad'})
        finally:
            store.close()
        with self.assertRaises(ValueError):
            local_ai.load_settings()


class LocalPayloadTests(unittest.TestCase):
    def test_vision_input_rejects_non_png_oversized_and_large_dimensions(self):
        settings = {**local_ai.DEFAULTS, 'model': 'fixture-model'}
        for image in ('https://img.alicdn.com/a.png', b'not a png', b'\x89PNG\r\n\x1a\n' + b'x' * (1024 * 1024),
                      png(513, 1, b'\xff\0\0\xff' * 513)):
            with self.subTest(image=str(image)[:40]), self.assertRaises(ValueError):
                local_ai.AnalysisRequest(settings, 'fixture text', image=image)
        self.assertEqual(local_ai.AnalysisRequest(settings, 'text').request_limit, 64 * 1024)
        self.assertEqual(local_ai.AnalysisRequest(settings, 'text', image=png(1, 1, b'\xff\0\0\xff')).request_limit, 2 * 1024 * 1024)

    def test_model_list_validates_ids_filters_cloud_and_keeps_stable_unique_order(self):
        data = {'object': 'list', 'data': [{'id': 'model-b', 'owned_by': 'fixture secret'},
                {'id': 'model-a'}, {'id': 'model-b'}, {'id': 'remote:cloud'}, {'id': 'REMOTE-CLOUD'}]}
        self.assertEqual(local_ai.parse_models(data), ['model-b', 'model-a'])
        self.assertEqual(local_ai.parse_models({'data': []}), [])
        for data in ({}, {'data': {}}, {'data': [None]}, {'data': [{'id': ''}]},
                     {'data': [{'id': 'bad\nmodel'}]}, {'data': [{'id': []}]},
                     {'data': [{'id': 'm' * 201}]}, {'data': [{'id': 'm'}] * 501}):
            with self.subTest(data=str(data)[:50]), self.assertRaises(ValueError) as error:
                local_ai.parse_models(data)
            self.assertNotIn('secret', str(error.exception))

    def test_only_loopback_literal_endpoints_are_accepted_and_localhost_is_normalized(self):
        self.assertEqual(local_ai.endpoint('http://localhost:1234/v1/'), ('127.0.0.1', 1234))
        self.assertEqual(local_ai.endpoint('http://[::1]:11434/v1'), ('::1', 11434))
        for url in ('https://127.0.0.1:1234/v1', 'http://127.0.0.2:1234/v1', 'http://127.1:1234/v1',
                    'http://localhost.evil.test:1234/v1', 'http://user@127.0.0.1:1234/v1', 'http://127.0.0.1/v1',
                    'http://127.0.0.1:1234/v1?x=1', 'http://127.0.0.1:1234/v1#', 'http://127.0.0.1:1234/v1/other',
                    'http://127.0.0.1:1234/v1\r\n', 'http://127.0.0.1:65536/v1', 'http://[', None):
            with self.subTest(url=url), self.assertRaises(ValueError):
                local_ai.endpoint(url)

    def test_text_projection_omits_original_analysis_images_credentials_and_identifiers(self):
        record = full_record()
        record['cookie'] = 'fixture secret'
        record['商品信息']['credentials'] = 'fixture secret'
        record['卖家信息']['卖家ID'] = 'fixture-id'
        before = copy.deepcopy(record)
        text = local_ai.product_text(record)
        payload = json.loads(text)
        self.assertEqual(payload['商品文字']['当前售价'], 0)
        self.assertIn('卖家收到的评价列表', payload['卖家公开信息摘要'])
        for excluded in ('fixture secret', 'fixture-id', 'https://img.', '演示卖家', 'ai_analysis', 'is_recommended', '需确认维修历史'):
            self.assertNotIn(excluded, text)
        self.assertEqual(record, before)

    def test_long_fields_are_explicitly_shortened_and_malformed_fields_are_omitted(self):
        record = full_record()
        record['商品信息']['商品描述'] = '长' * 100000
        record['商品信息']['当前售价'] = 10 ** 500
        record['卖家信息']['卖家收到的评价列表'] *= 10
        data = json.loads(local_ai.product_text(record))
        self.assertTrue(data['内容有截短'])
        self.assertEqual(len(data['商品文字']['商品描述']), 2400)
        self.assertEqual(len(data['卖家公开信息摘要']['卖家收到的评价列表']), 5)
        self.assertNotIn('当前售价', data['商品文字'])
        with self.assertRaises(ValueError):
            local_ai.product_text({'商品信息': {'商品标题': []}})
        with self.assertRaises(ValueError):
            local_ai.product_text(None)

    def test_uncertain_and_rejection_remain_distinct_and_schema_is_strict(self):
        self.assertEqual(local_ai.parse_result(result_fixture())['recommendation'], 'uncertain')
        for changes in ({'recommendation': False}, {'recommendation': []}, {'reason': ''}, {'risk_tags': 'x'},
                        {'questions': ['x'] * 11}, {'checks': [{'criterion': 'x', 'verdict': 'pass'}]}, {'unknown': 'secret'}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                local_ai.parse_result({**result_fixture(), **changes})
        for text in ('{"recommendation":"reject","recommendation":"recommend"}', '{"x":NaN}', '```json\n{}\n```', '[' * 1200):
            with self.subTest(text=text[:40]), self.assertRaises(ValueError):
                local_ai._json(text)


class LocalTransportTests(unittest.TestCase):
    def setUp(self):
        self.requests = []
        self.response = response_fixture()
        self.status = 200
        self.content_type = 'application/json'
        self.length = None
        self.entered = threading.Event()
        self.release = threading.Event()
        self.stall = False
        case = self
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass
            def do_POST(self):
                body = self.rfile.read(int(self.headers['Content-Length']))
                case.requests.append((self.path, dict(self.headers), json.loads(body)))
                self.respond()
            def do_GET(self):
                case.requests.append((self.path, dict(self.headers), None))
                self.respond()
            def respond(self):
                case.entered.set()
                data = case.response if isinstance(case.response, bytes) else json.dumps(case.response, ensure_ascii=False).encode('utf8')
                self.send_response(case.status)
                self.send_header('Content-Type', case.content_type)
                self.send_header('Content-Length', str(len(data)) if case.length is None else case.length)
                self.send_header('Location', 'https://example.invalid/never-follow')
                self.end_headers()
                if case.stall:
                    case.release.wait(5)
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    pass
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.cleanup)

    def cleanup(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def job(self):
        return local_ai.AnalysisRequest({**local_ai.DEFAULTS, 'model': 'fixture-model',
            'base_url': f'http://localhost:{self.server.server_port}/v1', 'timeout': 30}, local_ai.product_text(full_record()))

    def test_real_loopback_request_is_text_only_and_ignores_environment_proxy_and_cloud_keys(self):
        with patch.dict(os.environ, {'HTTP_PROXY': 'http://invalid:1', 'OPENAI_API_KEY': 'fixture secret'}):
            result = self.job().run()
        self.assertEqual(result, result_fixture())
        path, headers, payload = self.requests[0]
        self.assertEqual(path, '/v1/chat/completions')
        self.assertNotIn('Authorization', headers)
        self.assertNotIn('Cookie', headers)
        self.assertNotIn('fixture secret', json.dumps(payload))
        self.assertFalse(payload['stream'])
        self.assertEqual(payload['model'], 'fixture-model')
        self.assertEqual(payload['response_format']['json_schema']['schema'], local_ai.SCHEMA)
        self.assertTrue(all(isinstance(row['content'], str) for row in payload['messages']))

    def test_vision_request_embeds_only_png_pixels_with_text_and_keeps_original_schema(self):
        encoded = png(2, 1, b'\xff\0\0\xff' * 2)
        job = local_ai.AnalysisRequest(self.job().settings, 'fixture product text', image=encoded)
        self.assertEqual(job.run(), result_fixture())
        path, headers, payload = self.requests[0]
        self.assertEqual(path, '/v1/chat/completions')
        content = payload['messages'][1]['content']
        self.assertEqual(content[0]['type'], 'text')
        self.assertIn('fixture product text', content[0]['text'])
        self.assertEqual(content[1]['type'], 'image_url')
        self.assertEqual(base64.b64decode(content[1]['image_url']['url'].split(',', 1)[1]), encoded)
        self.assertTrue(content[1]['image_url']['url'].startswith('data:image/png;base64,'))
        self.assertNotIn('https://', json.dumps(payload))
        self.assertNotIn('Authorization', headers)
        self.assertEqual(payload['response_format']['json_schema']['schema'], local_ai.SCHEMA)
        self.assertIn('辨认不清', payload['messages'][0]['content'])

    def test_vision_body_can_exceed_text_limit_but_unsupported_vision_never_falls_back(self):
        pixels = os.urandom(128 * 128 * 4)
        encoded = png(128, 128, pixels)
        job = local_ai.AnalysisRequest(self.job().settings, 'text', image=encoded)
        job.run()
        self.assertGreater(len(json.dumps(self.requests[-1][2]).encode('utf8')), 64 * 1024)
        self.status = 400
        with self.assertRaises(ValueError):
            local_ai.AnalysisRequest(self.job().settings, 'text', image=encoded).run()
        self.assertEqual(len(self.requests), 2)

    def test_model_list_uses_only_get_and_no_credentials_or_inference(self):
        self.response = {'data': [{'id': 'fixture-model'}, {'id': 'other'}, {'id': 'remote-cloud'}]}
        with patch.dict(os.environ, {'HTTP_PROXY': 'http://invalid:1', 'OPENAI_API_KEY': 'fixture secret'}):
            self.assertEqual(local_ai.ModelListRequest(self.job().settings).run(), ['fixture-model', 'other'])
        self.assertEqual(len(self.requests), 1)
        path, headers, body = self.requests[0]
        self.assertEqual(path, '/v1/models')
        self.assertIsNone(body)
        self.assertNotIn('Cookie', headers)
        self.assertNotIn('Authorization', headers)

    def test_connection_test_sends_only_fixed_probe_and_accepts_boolean_true(self):
        self.response = response_fixture({'ok': True})
        settings = {**self.job().settings, 'criteria': 'fixture private requirement'}
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'fixture secret'}):
            self.assertIs(local_ai.ConnectionTestRequest(settings).run(), True)
        path, headers, body = self.requests[0]
        self.assertEqual(path, '/v1/chat/completions')
        self.assertEqual(body['response_format']['json_schema']['name'], 'connection_test')
        self.assertEqual(body['model'], 'fixture-model')
        self.assertEqual(body['max_tokens'], 128)
        self.assertFalse(body['stream'])
        self.assertNotIn('private requirement', json.dumps(body))
        self.assertNotIn('fixture secret', json.dumps(headers))
        self.assertNotIn('商品', json.dumps(body, ensure_ascii=False))

    def test_connection_test_rejects_false_truthy_empty_or_mismatched_responses(self):
        for value in ({'ok': False}, {'ok': 'true'}, {'ok': 1}, {}, {'ok': True, 'secret': 'fixture secret'}):
            self.response = response_fixture(value)
            with self.subTest(value=value), self.assertRaises(ValueError) as error:
                local_ai.ConnectionTestRequest(self.job().settings).run()
            self.assertNotIn('secret', str(error.exception))
        with self.assertRaises(ValueError):
            local_ai.ConnectionTestRequest({**self.job().settings, 'model': ''})

    def test_model_list_and_connection_test_share_redirect_bounds_and_cancellation(self):
        for request_type in (local_ai.ModelListRequest, local_ai.ConnectionTestRequest):
            for status in (302, 401):
                self.status = status
                with self.subTest(request_type=request_type, status=status), self.assertRaises(ValueError):
                    request_type(self.job().settings).run()
            self.status = 200
            self.response = b'x' * (local_ai.RESPONSE_LIMIT + 1)
            with self.assertRaises(ValueError):
                request_type(self.job().settings).run()
            job = request_type(self.job().settings)
            job.cancel()
            count = len(self.requests)
            with self.assertRaises(ValueError):
                job.run()
            self.assertEqual(len(self.requests), count)

    def test_redirect_and_non_success_never_retry(self):
        for status in (302, 400, 401, 404, 500):
            self.status = status
            with self.subTest(status=status), self.assertRaises(ValueError):
                self.job().run()
        self.assertEqual(len(self.requests), 5)

    def test_response_bounds_types_and_finish_reason_fail_without_echoing_body(self):
        cases = [(b'fixture secret', 'text/html', None), (b'x', 'application/json', str(local_ai.RESPONSE_LIMIT + 1)),
                 (b'x', 'application/json', '²'), (b'x', 'application/json', '9' * 5000),
                 (b'x' * (local_ai.RESPONSE_LIMIT + 1), 'application/json', None),
                 ({'choices': []}, 'application/json', None), (response_fixture({}), 'application/json', None),
                 ({'choices': [{'finish_reason': 'length', 'message': {'content': 'fixture secret'}}]}, 'application/json', None)]
        for body, content_type, length in cases:
            self.response, self.content_type, self.length = body, content_type, length
            with self.subTest(body=str(body)[:50]), self.assertRaises(ValueError) as error:
                self.job().run()
            self.assertNotIn('secret', str(error.exception))

    def test_cancel_before_request_makes_no_connection_and_cancel_during_read_unblocks(self):
        job = self.job()
        job.cancel()
        with self.assertRaises(ValueError):
            job.run()
        self.assertFalse(self.requests)
        self.stall = True
        job = self.job()
        errors = []
        def run():
            try:
                job.run()
            except ValueError as exc:
                errors.append(exc)
        ready, continue_reading = threading.Event(), threading.Event()
        original_getresponse = http.client.HTTPConnection.getresponse
        def getresponse(connection):
            response = original_getresponse(connection)
            ready.set()
            self.assertTrue(continue_reading.wait(3))
            return response
        with patch('gamefixkit.local_ai.http.client.HTTPConnection.getresponse', autospec=True, side_effect=getresponse):
            worker = threading.Thread(target=run, daemon=True)
            worker.start()
            self.assertTrue(ready.wait(2))
            job.cancel()
            continue_reading.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertTrue(errors)

    def test_overall_deadline_stops_waiting_even_when_server_stalls(self):
        self.stall = True
        real_timer = threading.Timer
        def timer(seconds, callback):
            self.assertEqual(seconds, 30)
            return real_timer(.1, callback)
        job = self.job()
        started = time.monotonic()
        with patch('gamefixkit.local_ai.threading.Timer', side_effect=timer), self.assertRaises(ValueError):
            job.run()
        self.assertLess(time.monotonic() - started, 2)
        self.assertTrue(job.cancelled.is_set())
