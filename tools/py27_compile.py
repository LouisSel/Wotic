# -*- coding: utf-8 -*-
"""Compile or syntax-check Python sources with Python 2.7, the client's version.

build.py runs this file with a Python 2.7 interpreter. It must stay valid
Python 2.7 (and Python 3, so the Python 3 linter can read it).

    python2.7 py27_compile.py compile JOBS.json
        JOBS.json: {"timestamp": <int>,
                    "files": [{"src": ..., "dst": ..., "dfile": ...}, ...]}
        Writes one .pyc per job. dfile is the file name stored in the code
        objects (shown in tracebacks); build.py passes the in-game path so no
        local path ends up in a package. The source mtime in the .pyc header
        is replaced by the fixed timestamp, so the same source always gives
        the same bytes. The client loads .pyc files from packages without
        their .py, so it never compares that timestamp.

    python2.7 py27_compile.py check PATH [PATH ...]
        Compiles every .py file under the given files/folders in memory and
        reports syntax errors. Writes nothing.
"""
from __future__ import absolute_import, division, print_function

import io
import json
import os
import py_compile
import struct
import sys


def compile_jobs(job_file):
    with io.open(job_file, 'rb') as handle:
        jobs = json.loads(handle.read().decode('utf-8'))
    stamp = struct.pack('<I', int(jobs['timestamp']) & 0xFFFFFFFF)
    for job in jobs['files']:
        py_compile.compile(job['src'], cfile=job['dst'], dfile=str(job['dfile']), doraise=True)
        with open(job['dst'], 'r+b') as handle:
            handle.seek(4)  # header: 4-byte magic, then 4-byte source mtime
            handle.write(stamp)
    return 0


def check_paths(paths):
    failures = 0
    checked = 0
    for path in _python_files(paths):
        with open(path, 'rb') as handle:
            source = handle.read()
        try:
            compile(source.replace(b'\r\n', b'\n'), path, 'exec', 0, True)
        except SyntaxError as error:
            failures += 1
            print('%s:%s: %s' % (path, error.lineno, error.msg))
        checked += 1
    print('checked %d file(s) with Python %d.%d, %d error(s)'
          % ((checked,) + tuple(sys.version_info[:2]) + (failures,)))
    return 1 if failures else 0


def _python_files(paths):
    for path in paths:
        if os.path.isfile(path):
            yield path
            continue
        for root, dirs, files in os.walk(path):
            dirs[:] = sorted(d for d in dirs if d != '__pycache__')
            for name in sorted(files):
                if name.endswith('.py'):
                    yield os.path.join(root, name)


def main(argv):
    if sys.version_info[:2] != (2, 7):
        sys.stderr.write('py27_compile.py must run under Python 2.7, not %d.%d\n'
                         % tuple(sys.version_info[:2]))
        return 2
    if len(argv) == 3 and argv[1] == 'compile':
        try:
            return compile_jobs(argv[2])
        except py_compile.PyCompileError as error:
            sys.stderr.write(error.msg + '\n')
            return 1
    if len(argv) >= 3 and argv[1] == 'check':
        return check_paths(argv[2:])
    sys.stderr.write(__doc__)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
