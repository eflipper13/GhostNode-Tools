"""Exercise the installed wheel outside the checkout with synthetic data."""
from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
import sysconfig
import venv
import zipfile

from scripts.check_venv_entrypoints import invalid_entrypoints

ROOT = Path(__file__).resolve().parents[1]


def test_entrypoint_checker_detects_relocated_shebang(tmp_path):
    target = tmp_path / 'final'
    (target / 'bin').mkdir(parents=True)
    (target / 'bin' / 'python').symlink_to(sys.executable)
    (target / 'bin' / 'ghostnode').write_text('#!/removed/staging/bin/python\n')
    assert invalid_entrypoints(target) == ['ghostnode']
    (target / 'bin' / 'ghostnode').write_text(f'#!{target}/bin/python\n')
    assert invalid_entrypoints(target) == []


def test_wheel_installed_outside_checkout_serves_assets(tmp_path):
    wheels = tmp_path / 'wheels'
    wheels.mkdir()
    subprocess.run([sys.executable, '-m', 'pip', 'wheel', '--no-deps', '--no-build-isolation',
                    '--wheel-dir', str(wheels), str(ROOT)], check=True, capture_output=True, text=True)
    wheel = next(wheels.glob('ghostnode_tools-*.whl'))
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        for path in ('ghostnode/templates/dashboard.html', 'ghostnode/static/favicon-v4.svg',
                     'ghostnode/static/favicon-concept-3.svg'):
            assert path in names
        assert any(name.endswith('/LICENSE') for name in names)
        metadata = next(name for name in names if name.endswith('.dist-info/METADATA'))
        assert 'License-Expression: MIT' in archive.read(metadata).decode()
    environment = tmp_path / 'venv'
    venv.create(environment, with_pip=True)
    child_site = next((environment / "lib").glob("python*/site-packages"))
    (child_site / "qa_dependencies.pth").write_text(sysconfig.get_paths()["purelib"] + "\n")
    python = environment / 'bin' / 'python'
    subprocess.run([str(python), '-m', 'pip', 'install', '--ignore-installed', '--no-deps', str(wheel)],
                   cwd=tmp_path, check=True, capture_output=True, text=True)
    assert invalid_entrypoints(environment) == []
    script = '''import sys
sys.path.insert(0, 'CHILD_SITE')
import asyncio, pathlib, ghostnode, httpx
from ghostnode import web
from ghostnode.config import Config
from ghostnode.intelligence.db import IntelligenceDB
from datetime import datetime, timezone
resolved = pathlib.Path(ghostnode.__file__).resolve()
assert resolved.is_relative_to(pathlib.Path('CHILD_SITE').resolve()), resolved
assert not resolved.is_relative_to(pathlib.Path('SOURCE').resolve()), resolved
with IntelligenceDB(pathlib.Path('synthetic.sqlite3')):
    pass
web._intelligence_path = lambda: pathlib.Path('synthetic.sqlite3')
web.collect_dashboard = lambda config: {'status':'OK','updated_at':datetime.now(timezone.utc).isoformat(),'data':{'first_run':{'status':'OK'}},'alerts':[]}
async def check():
    app = web.create_app(Config(dashboard_network_config='NONEXISTENT'))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://127.0.0.1') as client:
        for route in ('/', '/favicon-v4.svg', '/favicon-concept-3.svg', '/api/intelligence/overview'):
            response=await client.get(route)
            assert response.status_code == 200,(route,response.status_code)
asyncio.run(check())
'''.replace('SOURCE', str(ROOT)).replace('CHILD_SITE', str(child_site)).replace('NONEXISTENT', str(tmp_path / 'missing.json'))
    checked = subprocess.run([str(python), '-c', script], cwd=tmp_path,
                             capture_output=True, text=True, env={**os.environ, 'PYTHONPATH': ''})
    assert checked.returncode == 0, checked.stderr
    result = subprocess.run([str(environment / 'bin' / 'ghostnode'), '--version'], cwd=tmp_path,
                            check=True, capture_output=True, text=True)
    assert '0.3.18' in result.stdout
