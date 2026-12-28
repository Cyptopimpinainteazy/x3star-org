#!/usr/bin/env python3
"""Run the local workspace with a persistent private connector-encryption key.

No provider credentials are generated or printed. Production should supply
CONNECTOR_ENCRYPTION_KEY through its existing secret-management mechanism.
"""
import argparse
import fcntl
import os
from pathlib import Path

from cryptography.fernet import Fernet
import uvicorn

ROOT = Path(__file__).resolve().parent.parent


def configure_local_key():
    if os.environ.get('CONNECTOR_ENCRYPTION_KEY'):
        Fernet(os.environ['CONNECTOR_ENCRYPTION_KEY'].encode('ascii'))
        return
    key_file = ROOT / 'data' / 'connector.key'
    key_file.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(key_file, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        os.fchmod(fd, 0o600)
        key = os.read(fd, 256).strip()
        if not key:
            key = Fernet.generate_key()
            os.write(fd, key + b'\n')
            os.fsync(fd)
        Fernet(key)
        os.environ['CONNECTOR_ENCRYPTION_KEY'] = key.decode('ascii')
    finally:
        os.close(fd)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port',type=int,default=8010)
    args=parser.parse_args()
    os.chdir(ROOT)
    configure_local_key()
    os.environ.setdefault('SECURE_COOKIES','0')
    os.environ.setdefault('REDIS_URL','redis://127.0.0.1:6379')
    uvicorn.run('main:app',host='127.0.0.1',port=args.port)
