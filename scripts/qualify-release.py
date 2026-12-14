import argparse
import http.cookiejar
import json
import secrets
import subprocess
from pathlib import Path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener
from uuid import uuid4


def admin_bootstrap(workspace, project, values):
    snippet = (
        'import json,sys; from app.cli import provision_admin; from app.schemas import Registration; '
        'provision_admin(Registration.model_validate(json.load(sys.stdin)))'
    )
    subprocess.run(
        ['docker', 'compose', '-p', project, 'exec', '-T', 'backend', 'python', '-c', snippet],
        cwd=workspace, input=json.dumps(values).encode(), check=True, timeout=30,
    )


def exercise(options):
    origin = f'http://localhost:{options.port}'
    cookies = http.cookiejar.CookieJar()
    client = build_opener(HTTPCookieProcessor(cookies))

    def request(path, body=None, expected=200):
        headers = {'Origin': origin}
        if body is not None:
            headers['Content-Type'] = 'application/json'
            csrf = next((cookie.value for cookie in cookies if cookie.name == 'rr_csrf'), None)
            if csrf:
                headers['X-CSRF-Token'] = csrf
            if path == '/api/v1/jobs':
                headers['Idempotency-Key'] = uuid4().hex
        target = Request(origin + path, json.dumps(body).encode() if body is not None else None, headers)
        try:
            answer = client.open(target, timeout=15)
        except HTTPError as error:
            if error.code != expected:
                raise
            answer = error
        with answer:
            assert answer.status == expected
            return answer.read()

    spec = json.loads(request('/api/openapi.json'))
    assert spec['info']['version'] == '1.0.0'
    assert json.loads(request('/api/v1/health/ready'))['status'] == 'ready'
    assert b'<html' in request('/')
    if options.phase == 'create':
        def credentials(prefix):
            return {'email': f'{prefix}-{uuid4().hex}@example.com', 'password': secrets.token_urlsafe(32)}

        admin = credentials('m5-admin')
        admin_bootstrap(options.workspace, options.project, {**admin, 'display_name': 'M5 Test Admin'})
        assert json.loads(request('/api/v1/auth/login', admin))['user']['role'] == 'ADMIN'
        assert json.loads(request('/api/v1/admin/artifacts'))['items']
        request('/api/v1/auth/logout', {}, 204)
        user = credentials('m5-user')
        request('/api/v1/auth/register', {**user, 'display_name': 'M5 Verification'}, 201)
    else:
        saved = json.loads(options.state.read_bytes())
        user = saved['user']
    assert json.loads(request('/api/v1/auth/login', user))['user']['role'] == 'USER'
    release = json.loads(request('/api/v1/benchmark/overview'))['release']
    assert release['version'] == '0.1.0' and release['counts']['reactions'] == 3814
    capabilities = json.loads(request('/api/v1/capabilities'))
    if options.phase == 'worker-offline':
        assert not capabilities['checkpoint_available']
        assert capabilities['reason'] == 'WORKER_UNAVAILABLE'
        previous_job = json.loads(request('/api/v1/jobs/' + saved['job_id']))
        assert previous_job['status'] == 'SUCCEEDED'
        configuration = previous_job['configuration']
        assert json.loads(request('/api/v1/jobs', configuration, 503))['error']['code'] == 'WORKER_UNAVAILABLE'
        print(json.dumps({'phase': options.phase, 'job': saved['job_id'], 'submission': 503,
                          'readiness': 200, 'benchmark_replay': 200}))
        return
    model = next(item for item in capabilities['models'] if item['available'])
    assert model['arm'] == 'augmented' and model['seed'] == 42 and model['verified_inputs'] == 3556
    assert not capabilities['live_prediction_available']
    if options.phase == 'create':
        choice = json.loads(request(f"/api/v1/models/{model['id']}/inputs?reaction_id=45033"))['items'][0]
        query = {'mode':'checkpoint', 'benchmark_list_id':choice['benchmark_list_id'],
                 'protocol_id':'primary', 'seed':42, 'arms':['augmented']}
        job_id = json.loads(request('/api/v1/jobs', query, 202))['id']
        state = {'user': user, 'job_id': job_id}
        options.state.write_text(json.dumps(state), encoding='utf-8')
    else:
        job_id = saved['job_id']
    job_path = '/api/v1/jobs/' + job_id
    deadline = monotonic() + 30
    while monotonic() < deadline:
        status = json.loads(request(job_path))['status']
        if status == 'SUCCEEDED':
            break
        assert status in ('QUEUED', 'RUNNING'), status
        sleep(0.2)
    else:
        raise TimeoutError('Checkpoint did not finish')
    result = json.loads(request(job_path + '/results'))
    assert result['origin'] == 'CHECKPOINT_INFERENCE'
    run = result['runs'][0]
    assert len(run['rankings']) == 9 and run['reference_rank'] == run['frozen_reference_rank']
    feature = json.loads(request(job_path + f"/features/{model['id']}/1"))
    assert len(feature['features']) == 7
    assert b'CHECKPOINT_INFERENCE' in request(job_path + '/export?format=csv')
    assert json.loads(request(job_path + '/export?format=json&include_features=true'))['frozen_features']
    assert any(job['id'] == job_id for job in json.loads(request('/api/v1/jobs?reaction_id=45033'))['items'])
    print(json.dumps({'phase':options.phase, 'version':spec['info']['version'], 'release':release['version'],
                      'reaction':45033, 'job':job_id, 'rankings':len(run['rankings']), 'features':len(feature['features'])}))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('phase', choices=('create', 'verify', 'worker-offline'))
    projects = {'retrorank-m5-clean': 5517, 'retrorank-m5-restore': 5518, 'retrorank-m5-clean-final': 5519}
    parser.add_argument('--project', choices=projects, required=True)
    parser.add_argument('--port', choices=projects.values(), type=int, required=True)
    parser.add_argument('--workspace', type=Path, required=True)
    parser.add_argument('--state', type=Path, required=True)
    args = parser.parse_args()
    if args.port != projects[args.project]:
        parser.error('Use the port assigned to this verification project')
    exercise(args)
