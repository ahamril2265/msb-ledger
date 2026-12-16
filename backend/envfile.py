"""Load settings from the project's `.env` file (if there is one) into the environment.
Real environment variables always win, and empty values in the file are ignored, so on Vercel
(which has no .env file) nothing changes. No extra package needed."""
import os

_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '.env')


def load(path=_PATH):
    if not os.path.isfile(path):
        return
    with open(path, encoding='utf-8') as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith('#') or '=' not in line:
                continue
            key, _, value = line.partition('=')
            key, value = key.strip(), value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in '"\'':
                value = value[1:-1]
            if key and value and key not in os.environ:
                os.environ[key] = value


load()
