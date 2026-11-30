"""Read-only contract regression checks; never runs preparation or teardown.

Run: python scripts/p0/validate_admin.py
Optional PINNED_SCRIPT and EFFECTIVE_INSTALL environment variables point to
the independently reviewed local evidence files.
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[2]
ADMIN = ROOT / 'scripts/p0/admin-prepare.sh'
text = ADMIN.read_text()
bash = shutil.which('bash')
git_bash = Path('C:/Program Files/Git/bin/bash.exe')
if git_bash.exists():
    bash = str(git_bash)
assert bash, 'bash required for syntax validation'
subprocess.run([bash, '-n', str(ADMIN)], check=True)

def embedded(marker):
    return text.split("<<'" + marker + "'\n", 1)[1].split('\n' + marker, 1)[0] + '\n'

spec = importlib.util.spec_from_file_location('p0_ssh', ROOT / 'backend/app/provisioning/ssh.py')
module = importlib.util.module_from_spec(spec)
import sys
sys.modules[spec.name] = module
spec.loader.exec_module(module)
archive = ROOT / 'frontend/public/releases/nimbusops-agent-1.0.0rc2-p0-selfservice2-ubuntu24.04-amd64.tar.gz'
assert hashlib.sha256(archive.read_bytes()).hexdigest() == '0598a5472e8fcf33ab05805921a3eb18cc57294d51ef63ca1664d401021744a0'
with tarfile.open(archive) as tf:
    installer = tf.extractfile('install.sh').read().decode()
effective = module.configure_installer_mode(module.namespace_installer(module.adapt_installer(installer), 'demo'), 'executor')
if os.environ.get('EFFECTIVE_INSTALL'):
    assert effective == Path(os.environ['EFFECTIVE_INSTALL']).read_text()
unit = effective.split('<<EOF\n', 1)[1].split('\nEOF', 1)[0] + '\n'
for key, value in {'$target': '/opt/nimbusops-agent-demo', '$state': '/var/lib/nimbusops-agent-demo', '$tls_service': '', '$server': 'https://127.0.0.1:28443', '$hostname': 'ubuntuserver'}.items():
    unit = unit.replace(key, value)
assert embedded('UNIT_BODY') == unit, 'teardown must recognize exact effective unit'
if os.environ.get('PINNED_SCRIPT'):
    assert hashlib.sha256(Path(os.environ['PINNED_SCRIPT']).read_bytes()).hexdigest() == 'a013624bf480d1a8193865a24923bd8b80386b5cf700982293317eb965f01a26'

with tempfile.TemporaryDirectory() as directory:
    directory = Path(directory)
    helper = directory / 'helper.sh'
    helper.write_text(embedded('HELPER_BODY'), newline='\n')
    subprocess.run([bash, '-n', str(helper)], check=True)
    # Ownership check runs in isolation; wrong name, label, or ID must fail.
    owner = directory / 'owner.py'
    owner.write_text(embedded('OWNER_PY'))
    metadata = directory / 'container.json'
    name = 'nimbusops-nginx-demo-12345678'
    dep = '11111111-1111-1111-1111-111111111111'
    good = {'Name': '/' + name, 'Id': 'a' * 64, 'Config': {'Labels': {'nimbusops.managed': 'true', 'nimbusops.deployment': dep}}}
    cases = [good, {**good, 'Name': '/historical'}, {**good, 'Id': 'bad'}, {**good, 'Config': {'Labels': {'nimbusops.managed': 'true', 'nimbusops.deployment': 'historical'}}}, {**good, 'Config': {'Labels': {'nimbusops.managed': 'false', 'nimbusops.deployment': dep}}}]
    for i, case in enumerate(cases):
        metadata.write_text(json.dumps([case]))
        result = subprocess.run([sys.executable, str(owner), str(metadata), name, dep], capture_output=True)
        assert (result.returncode == 0) == (i == 0), f'ownership case {i}'
    identity_check = directory / 'identity.py'
    identity_check.write_text(embedded('HOST_PY'))
    demo_identity = directory / 'demo.json'
    old_identity = directory / 'historical.json'
    demo_identity.write_text(json.dumps({'host_id': dep}))
    # Historical identity absence is expected on the pinned VM. A present
    # identity still adds a collision guard; malformed content fails closed.
    for historical, accepted in [(None, True), ('22222222-2222-2222-2222-222222222222', True), (dep, False), ('invalid', False)]:
        if historical is not None:
            old_identity.write_text(json.dumps({'host_id': historical}))
        result = subprocess.run([sys.executable, str(identity_check), str(demo_identity), str(old_identity)], capture_output=True)
        assert (result.returncode == 0) == accepted, f'historical identity case {historical}'
assert 'for p in /usr/local/sbin/nimbusops-p0-cleanup /usr/local/sbin/nimbusops-p0-teardown' in text
assert text.index('legacy-companion-review-required') < text.index('--cacert "$work/ca.crt"')
assert 'docker rm "$container"' in text
assert not re.search(r'docker\s+(?:system|volume|network|image)\s+(?:prune|rm)', text)
assert text.index('--cacert "$work/ca.crt"') < text.index('install -o root -g root -m 0644')
assert text.index('visudo -cf "$work/rule"') < text.index('install -o root -g root -m 0440')
print('PASS bash syntax (admin/helper), pinned artifact, effective unit, five ownership cases, four historical identity cases, legacy companion gate, TLS/activation ordering')
print('admin SHA256', hashlib.sha256(ADMIN.read_bytes()).hexdigest())
print('embedded helper SHA256', hashlib.sha256(embedded('HELPER_BODY').encode()).hexdigest())
