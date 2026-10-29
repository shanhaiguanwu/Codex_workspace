"""Smoke-test an installed FileLens using only its bundled runtime."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--app', required=True, type=Path)
    parser.add_argument('--fixtures', required=True, type=Path)
    parser.add_argument('--report', required=True, type=Path)
    parser.add_argument('--version', default='1.3.0', help='version recorded in the validation report')
    parser.add_argument('--baseline', type=Path, help='optional earlier payload for complete Office-file comparison')
    args = parser.parse_args()
    app, fixtures = args.app.resolve(), args.fixtures.resolve()
    python, worker = app/'runtime/python.exe', app/'worker.py'
    assert python.is_file() and worker.is_file() and (app/'FileLens.exe').is_file()
    component_report = {}
    assert (app/'runtime/office/converter/x2t.exe').is_file()
    assert not (app/'runtime/libreoffice/program/soffice.com').exists(), 'Old engine remains after upgrade'
    component_report['office_engine'] = 'ONLYOFFICE Community 10.0.0'
    cases = [(f'office/{name}', text) for name, text in [
        ('layout.doc', '季度报告'), ('layout.docx', '季度报告'),
        ('workbook.xls', '项目'), ('workbook.xlsx', '项目'),
        ('slides.ppt', '项目概览'), ('slides.pptx', '项目概览')]]
    cases += [('ocr/中文图片.png', '中文内容可以选择复制'), ('ocr/扫描文件.pdf', '中文内容可以选择复制')]
    results = []
    with tempfile.TemporaryDirectory(prefix='FileLens-release-check-') as temp:
        env = dict(os.environ, TEMP=temp, TMP=temp, PYTHONPATH='', PYTHONHOME='')
        for name, expected in cases:
            source = fixtures/name
            before = hashlib.sha256(source.read_bytes()).hexdigest()
            process = subprocess.run([str(python), str(worker)], input=json.dumps({'path':str(source)}),
                text=True, encoding='utf-8', capture_output=True, cwd=app, env=env, timeout=120)
            if process.returncode:
                raise RuntimeError(f'{name}: worker failed: {process.stderr[-1000:]}')
            result = json.loads(process.stdout)
            assert result.get('preview'), (name, result.get('message'))
            assert expected in result.get('page_text', ''), (name, result.get('text_message'))
            assert result.get('reflow_blocks'), (name, result.get('reflow_message'))
            if name.startswith('office/'):
                assert result.get('pages') == 2, (name, result.get('pages'))
                assert 'unregistered version' not in result['page_text'].lower()
                second = subprocess.run([str(python), str(worker)], input=json.dumps({'path':str(source), 'page':1}), text=True, encoding='utf-8', capture_output=True, cwd=app, env=env, timeout=120)
                assert second.returncode == 0, (name, second.stderr[-500:])
                page = json.loads(second.stdout)
                assert page.get('page') == 1 and page.get('page_text','').strip(), (name, page.get('message'))
                if source.suffix in ('.xls', '.xlsx'):
                    assert '第二个工作表' in page['page_text'], name
            assert hashlib.sha256(source.read_bytes()).hexdigest() == before, name
            results.append({'fixture':name, 'preview':True, 'text':True, 'responsive_layout':True,
                            'source_unchanged':True, 'text_source':result.get('text_source','native')})
            print('Installed runtime passed: '+name, flush=True)
    report = {'version':args.version, 'platform':'Windows x64', 'tests':results}
    report.update(component_report)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')

if __name__ == '__main__':
    main()
