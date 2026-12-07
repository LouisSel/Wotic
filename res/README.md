# Resources

Configs, XML and assets of the mods, one folder per mod key from
`modpack.toml`. Nothing is here yet. When a mod needs resources, use this
layout. `tools/build.py` picks it up without further configuration.

```
res/
  <key>/
    package/   copied unchanged into the mod's .wotmod, under res/
               (mirrors the game's res/ tree: e.g. package/text/... or
               package/gui/...)
    configs/   default user-editable settings, installed outside the package
               to <game>/mods/configs/wotic/<key>/
```

Rules:

- `package/` files are read-only for players, because they sit inside the
  `.wotmod`. Use it for assets and XML the mod reads.
- `configs/` files are meant to be edited by players. The mod must keep
  working when the file is missing or broken, falling back to built-in defaults.
- Never put files taken from the game client here. Only add assets you made
  or have the right to distribute.
- Python files do not go here: they belong in `src/<key>/`.
