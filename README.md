# Wotic

A World of Tanks modpack. First mod: an overlay for a vehicle's equipment and
crew slots in the garage (in development).

- Install, build and uninstall: [docs/README.md](docs/README.md)
- Code layout and rules: [CONTRIBUTING.md](CONTRIBUTING.md)
- Changes: [CHANGELOG.md](CHANGELOG.md)

Quick start for developers (Python 3.11+ and Python 2.7 installed):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
copy local.example.toml local.toml   # set your game folder
.venv\Scripts\python tools\build.py check
.venv\Scripts\python tools\build.py build
```

This repository contains no files from the game client.
