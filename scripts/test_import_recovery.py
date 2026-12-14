import json
import subprocess
from pathlib import Path
from time import perf_counter

PROJECT = 'retrorank-m5-import-fault'
CONTAINER = PROJECT + '-probe'
COMPOSE = ['docker', 'compose', '-p', PROJECT, '--profile', 'research']
SNAPSHOT = (
    'import json; from sqlalchemy import select,func; from app.db import engine; '
    'from app.benchmark import tables as t; db=engine().connect(); '
    'print(json.dumps({"published":db.scalar(select(func.count()).select_from(t.releases)'
    '.where(t.releases.c.status=="PUBLISHED")),"candidates":db.scalar(select(func.count())'
    '.select_from(t.candidates)), "ranks":db.scalar(select(func.count()).select_from(t.ranks))}))'
)


def docker(*args, **kwargs):
    return subprocess.run([*COMPOSE, *args], check=True, timeout=180, **kwargs)


def snapshot():
    output = docker('run', '--rm', '--no-deps', '-T', 'migrate', 'python', '-c', SNAPSHOT, stdout=subprocess.PIPE)
    return json.loads(output.stdout)


def exercise():
    assert Path.cwd().name == 'm5-final-clean'
    docker('up', '-d', '--wait', 'mysql')
    docker('run', '--rm', '-T', 'migrate')
    assert snapshot() == {'published':0, 'candidates':0, 'ranks':0}
    command = ['run', '--rm', '-T', 'importer', 'python', '-m', 'app.benchmark.cli', 'import']
    started = perf_counter()
    with subprocess.Popen([*COMPOSE, *command[:2], '--name', CONTAINER, *command[2:]],
                          stdout=subprocess.PIPE, text=True, encoding='utf-8') as probe:
        try:
            for line in probe.stdout:
                if '"phase": "CANDIDATES"' in line:
                    subprocess.run(['docker', 'kill', '-s', 'SIGKILL', CONTAINER], check=True, timeout=15)
                    break
            else:
                raise RuntimeError('No candidate stage was reached')
            assert probe.wait(timeout=20) != 0
        finally:
            if probe.poll() is None:
                probe.terminate()
    after_kill = snapshot()
    assert after_kill == {'published':0, 'candidates':0, 'ranks':0}
    interrupted = perf_counter() - started
    started = perf_counter()
    docker(*command, stdout=subprocess.DEVNULL)
    recovered = snapshot()
    assert recovered == {'published':1, 'candidates':140386, 'ranks':305120}
    print(json.dumps({'interrupted_after_seconds': round(interrupted, 3), 'after_kill': after_kill,
                      'recovery_seconds': round(perf_counter() - started, 3), 'recovered': recovered}))


if __name__ == '__main__':
    exercise()
