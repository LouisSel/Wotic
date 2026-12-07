# UI sources (Gameface)

The garage UI of the client is Gameface (HTML/CSS/JavaScript). The mods add
their elements to the game's own pages. Decided on 2026-12-06; the earlier
Flash placeholder has been removed.

```
ui/
  gameface/
    equipment/                   files of the equipment mod
      EquipmentTransfer.js       the "take from a tank" button and dropdown
      EquipmentTransfer.css      its styles
      EquipmentTransfer.html     layout of the (invisible) child view
```

`tools/build.py` packs `ui/gameface/<key>/` into the mod's `.wotmod` at
`res/gui/gameface/mods/wotic/<key>/`. The page addresses these files as
`coui://gui/gameface/mods/wotic/<key>/...`. The layout is declared in
`res/<key>/package/gui/gen_resources/com.wotic.<key>.json`, which gives the
id `R.mods.wotic.<key>.views.<Name>` used in Python.

## Where the equipment list is (client 2.4.2.1)

- **Hangar loadout** (the normal way). Route `hangar/loadout/equipment`.
  The page is `mono/hangar/main` (React 19), from the Python view
  `RandomHangar` → `LoadoutPresenter` → `EquipmentsPresenter`.
- **Older tank setup screen** (`HangarAmmunitionSetupView`, page
  `lobby/tanksetup/HangarAmmunitionSetup`). It still exists in the client
  but is not used for the normal hangar. It is supported too, just in case.

## How the button gets into the page

1. `setup_ui.py` adds a child view to `EquipmentsPresenter` (in its
   `_initChildren`) or to the old screen (in its `_onLoading`). The child's
   model calls `gf_mod_inject`. Important: `EquipmentsPresenter` is a nested
   `ViewComponent`. Its children must be added with `_registerChild`, which
   attaches them to the page's root view. With `setChildView` on the
   presenter itself, the child never becomes a sub-view of the page, and
   nothing is injected (found in the second in-game test).
2. OpenWG.Gameface (a separate mod the player installs) runs a small
   injector in every Gameface page. It sees our model and loads
   `EquipmentTransfer.js` and `.css` into that page.
3. The script reads our model through OpenWG's `ModelObserver` (`sources`,
   `busy`, re-read every second as a fallback). It calls `onTake` when a
   tank is chosen, and `onLog` to report what it found. These reports show
   up in `game.log` as `[wotic.equipment] [page] ...`.

No build step: plain ES modules and CSS. Sizes in `rem` (1rem is about 1px
at 100% scale, as in the game's own styles).

## Finding the cards and their devices

- **Hangar loadout:** a card is an element with the class
  `LoadoutItem_<hash>`. The page puts no device id into the DOM, so the
  script reads the card component's props (`intCD`, `item.disabled`)
  through React's data on the DOM node (`__reactFiber$...`). This is an
  internal of React, stable within a React version; the page uses React
  19.2.3.
- **Old screen:** a card contains an element with the id
  `<intCD>-device-bonuses`; the card is the ancestor `BaseCard_base_<hash>`.

Class names end in a hash that changes with patches, so only prefixes are
used. If a patch breaks either way, the button silently does not appear, and
the `[page]` line in `game.log` shows "cards found: 0". To check the pages
after a patch, extract them into `.game/res/` (see CONTRIBUTING.md,
"Reading the client's code").

## Dependency

[OpenWG.Gameface](https://gitlab.com/openwg/wot.gameface) (MIT), file
`net.openwg.gameface_<version>.wotmod`, installed by the player next to our
package. Tested against v1.2.2. Without it, the mod still loads. The button
is then missing, and `game.log` says why.
