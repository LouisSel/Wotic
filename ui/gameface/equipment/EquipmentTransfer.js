/*
 * Wotic: "take from a tank" button on the equipment cards.
 *
 * Loaded into the page that shows the equipment list by OpenWG.Gameface,
 * because setup_ui.py attaches a model named "WoticEquipmentTransfer" to the
 * game's view. Plain ES module, no build step.
 *
 * Finding a card and its device (intCD), client 2.4.2.1:
 * - Hangar loadout page (mono/hangar/main, React 19): a card is an element
 *   with a class "LoadoutItem_<hash>". The device is read from the card
 *   component's props (intCD, item) through React's data on the DOM node
 *   ("__reactFiber$..."), because the page puts no device id into the DOM.
 * - Older tank setup page: a card contains an element with the id
 *   "<intCD>-device-bonuses"; the card is the ancestor "BaseCard_base_<hash>".
 * Class names end in a hash that changes between game versions, so only the
 * prefixes are used. If a patch changes these, the button does not appear;
 * the page reports what it found to game.log ("[page] ...").
 *
 * Model (see setup_ui.py / ui_data.py): sources (JSON string), busy (bool),
 * onTake({intCD, vehicleInvID}), onLog({text}).
 */
import { ModelObserver } from "../../libs/model.js";

const FEATURE = "WoticEquipmentTransfer";
const LOADOUT_ITEM = /^LoadoutItem_[0-9a-f]{6,}$/;
const OLD_CARD_PREFIX = "BaseCard_base_";
const BONUSES_SUFFIX = "-device-bonuses";

const model = ModelObserver(FEATURE);
let sourcesText = null;
let sources = {};
let busy = false;
let menu = null; // { element, button }
let refreshQueued = false;
let lastReport = "";

// --- reporting to game.log ----------------------------------------------------

// To game.log through our model; if the model is not reachable, through the
// console (OpenWG.Gameface's own debug output uses console.error too).
function log(text) {
    try {
        const current = model.model;
        if (current && typeof current.onLog === "function") {
            current.onLog({ text: String(text) });
            return;
        }
        console.error(`[wotic] ${text} (model not reachable)`);
    } catch (error) {
        // nothing else to do: logging must never break the page
    }
}

// --- small DOM helpers ----------------------------------------------------------

function classParts(element) {
    const name = element && typeof element.className === "string" ? element.className : "";
    return name ? name.split(" ") : [];
}

function hasClass(element, test) {
    return classParts(element).some(test);
}

function setFlag(element, flag, on) {
    const parts = classParts(element).filter((part) => part && part !== flag);
    if (on) {
        parts.push(flag);
    }
    const next = parts.join(" ");
    if (next !== element.className) {
        element.className = next;
    }
}

function div(className, text) {
    const element = document.createElement("div");
    element.className = className;
    if (text !== undefined && text !== null) {
        element.textContent = text;
    }
    return element;
}

function stop(event) {
    event.stopPropagation();
}

// Keep the card (selecting, buying, dragging) from seeing our clicks.
function isolate(element, types) {
    types.forEach((type) => element.addEventListener(type, stop));
}

// --- finding the equipment cards --------------------------------------------------

function reactFiber(element) {
    const keys = Object.keys(element);
    for (let i = 0; i < keys.length; i++) {
        if (keys[i].indexOf("__reactFiber$") === 0) {
            return element[keys[i]];
        }
    }
    return null;
}

// The card component's props: { intCD, item: { disabled, locked, ... }, ... }
// The game greys a card out ("disabled") both when the device does not fit
// the tank and when it is not in the depot and cannot be bought (bounty
// devices). Only the first also sets "locked" (with a lockReason). The
// second is exactly when taking it from another tank helps, so only
// "locked" cards get no button.
function deviceFromReact(element) {
    let fiber = reactFiber(element);
    for (let depth = 0; fiber && depth < 15; depth++) {
        const props = fiber.memoizedProps;
        if (props && typeof props.intCD === "number" && props.item && typeof props.item === "object") {
            return { intCD: props.intCD, unfit: Boolean(props.item.locked) };
        }
        fiber = fiber.return;
    }
    return null;
}

function findNewCards(divs, found) {
    for (let i = 0; i < divs.length; i++) {
        if (!hasClass(divs[i], (part) => LOADOUT_ITEM.test(part))) {
            continue;
        }
        const device = deviceFromReact(divs[i]);
        if (device) {
            found.push({ card: divs[i], intCD: device.intCD, unfit: device.unfit });
        }
    }
}

function oldCardOf(element) {
    let node = element;
    for (let depth = 0; node && depth < 20; depth++) {
        if (hasClass(node, (part) => part.indexOf(OLD_CARD_PREFIX) === 0)) {
            return node;
        }
        node = node.parentElement;
    }
    return null;
}

// The old page does not show why a card is greyed out, so every card with
// sources gets a button; setup_ui.py checks the fit before taking anything.
function findOldCards(divs, found) {
    for (let i = 0; i < divs.length; i++) {
        const id = divs[i].id;
        if (!id || id.length <= BONUSES_SUFFIX.length
                || id.slice(-BONUSES_SUFFIX.length) !== BONUSES_SUFFIX) {
            continue;
        }
        const intCD = parseInt(id, 10);
        const card = oldCardOf(divs[i]);
        if (card && !isNaN(intCD)) {
            found.push({ card, intCD, unfit: false });
        }
    }
}

function findCards() {
    const found = [];
    const divs = document.getElementsByTagName("div");
    findNewCards(divs, found);
    findOldCards(divs, found);
    return found;
}

// --- the button on each card ---------------------------------------------------------

function availableCount(entry) {
    return entry.sources.filter((source) => !source.blocked).length;
}

function makeButton() {
    const button = div("wotic-take");
    button.appendChild(div("wotic-take__count", ""));
    button.appendChild(div("wotic-take__arrow"));
    isolate(button, ["mousedown", "mouseup", "dblclick", "contextmenu"]);
    button.addEventListener("click", (event) => {
        event.stopPropagation();
        toggleMenu(button);
    });
    return button;
}

function updateButton(button, intCD, entry) {
    button.woticIntCD = intCD;
    const available = availableCount(entry);
    const label = String(available);
    if (button.firstChild.textContent !== label) {
        button.firstChild.textContent = label;
    }
    setFlag(button, "wotic-take--none", available === 0);
    setFlag(button, "wotic-take--busy", busy);
}

function refresh() {
    refreshQueued = false;
    const cards = findCards();
    let buttons = 0;
    cards.forEach(({ card, intCD, unfit }) => {
        const entry = sources[String(intCD)];
        const wanted = Boolean(entry) && entry.sources.length > 0 && !unfit;
        let button = card.woticButton;
        if (button && button.parentElement !== card) {
            button = null;
        }
        if (!wanted) {
            if (button) {
                card.removeChild(button);
            }
            card.woticButton = null;
            return;
        }
        if (!button) {
            button = makeButton();
            card.appendChild(button);
            card.woticButton = button;
        }
        updateButton(button, intCD, entry);
        buttons++;
    });
    const report = `cards found: ${cards.length}, buttons shown: ${buttons}, `
        + `device types on other tanks: ${Object.keys(sources).length}`;
    if (report !== lastReport) {
        lastReport = report;
        log(report);
    }
    // The open dropdown is only redrawn when its data changes (readModel):
    // redrawing it here would replace the row under a resting pointer, and
    // Gameface only re-checks what is under the pointer when it moves.
    if (menu && !menu.button.parentElement) {
        closeMenu();
    }
}

function queueRefresh() {
    if (!refreshQueued) {
        refreshQueued = true;
        setTimeout(refresh, 100);
    }
}

// Changes inside our own elements (dropdown, buttons) need no new search for
// cards; reacting to them would make the script react to itself.
function isOwnNode(node) {
    for (let current = node, depth = 0; current && depth < 6; depth++) {
        if (classParts(current).some((part) => part.indexOf("wotic-") === 0)) {
            return true;
        }
        current = current.parentElement;
    }
    return false;
}

function onPageChanged(records) {
    if (!records || records.some((record) => !isOwnNode(record.target))) {
        queueRefresh();
    }
}

// --- the dropdown of tanks ---------------------------------------------------------

function toggleMenu(button) {
    const reopen = !menu || menu.button !== button;
    closeMenu();
    if (!reopen) {
        return;
    }
    const element = div("wotic-menu");
    isolate(element, ["mousedown", "mouseup", "dblclick", "contextmenu"]);
    element.addEventListener("mousedown", () => {
        if (menu) {
            menu.justDragged = false; // a drag that ended outside left it set
        }
    });
    // Gameface only hit-tests painted pixels, so a row's empty area may not
    // receive the click itself. The dropdown has a solid background and gets
    // every click inside it: find the row by the pointer's height instead.
    element.addEventListener("click", (event) => {
        event.stopPropagation();
        if (menu && menu.justDragged) {
            menu.justDragged = false; // the click that ends dragging the scrollbar
            return;
        }
        const row = rowAt(event);
        if (row && row.usable) {
            take(row.intCD, row.source.inv);
        }
    });
    // Gameface does not scroll by itself (the game's own lists set scrollTop
    // from wheel events too), so the list is scrolled here.
    element.addEventListener("wheel", (event) => {
        event.stopPropagation();
        scrollList(event.deltaY > 0 ? 1 : -1);
        highlight(rowAt(event));
    });
    element.addEventListener("mousemove", (event) => highlight(rowAt(event)));
    element.addEventListener("mouseleave", () => highlight(null));
    element.addEventListener("mouseup", endDrag);
    document.body.appendChild(element);
    menu = { element, button, rows: [], list: null, bar: null, thumb: null, drag: null };
    renderMenu();
    placeMenu();
    requestAnimationFrame(placeMenu);
}

function rowAt(event) {
    if (!menu || !menu.list) {
        return null;
    }
    // Only the visible list box counts: rows scrolled out of it still have a
    // position, and the scrollbar beside it must not pick a row.
    const area = menu.list.getBoundingClientRect();
    if (event.clientY < area.top || event.clientY >= area.bottom
            || event.clientX < area.left || event.clientX >= area.right) {
        return null;
    }
    for (let i = 0; i < menu.rows.length; i++) {
        const box = menu.rows[i].element.getBoundingClientRect();
        if (event.clientY >= box.top && event.clientY < box.bottom) {
            return menu.rows[i];
        }
    }
    return null;
}

// --- scrolling the list of tanks ----------------------------------------------------

function maxScroll(list) {
    return Math.max(0, list.scrollHeight - list.offsetHeight);
}

function setScroll(value) {
    const list = menu.list;
    list.scrollTop = Math.max(0, Math.min(maxScroll(list), Math.round(value)));
    updateThumb();
}

function scrollList(direction) {
    if (menu && menu.list) {
        setScroll(menu.list.scrollTop + direction * Math.max(30, menu.list.offsetHeight / 3));
    }
}

function updateThumb() {
    if (!menu || !menu.list) {
        return;
    }
    const { list, bar, thumb } = menu;
    const max = maxScroll(list);
    setFlag(bar, "wotic-menu__bar--hidden", max <= 0);
    if (max <= 0) {
        return;
    }
    const track = bar.offsetHeight || list.offsetHeight;
    const size = Math.max(16, Math.round(track * list.offsetHeight / list.scrollHeight));
    thumb.style.height = `${size}px`;
    thumb.style.top = `${Math.round((track - size) * list.scrollTop / max)}px`;
}

function startDrag(event) {
    event.stopPropagation();
    if (menu && menu.list) {
        menu.drag = { startY: event.clientY, startTop: menu.list.scrollTop, moved: false };
    }
}

function moveDrag(event) {
    if (!menu || !menu.drag) {
        return;
    }
    const { list, bar, thumb, drag } = menu;
    const free = (bar.offsetHeight || list.offsetHeight) - thumb.offsetHeight;
    if (free <= 0) {
        return;
    }
    drag.moved = true;
    setScroll(drag.startTop + (event.clientY - drag.startY) * maxScroll(list) / free);
}

function endDrag() {
    if (menu && menu.drag) {
        menu.justDragged = menu.drag.moved;
        menu.drag = null;
    }
}

function highlight(target) {
    if (!menu) {
        return;
    }
    menu.rows.forEach((row) => {
        setFlag(row.element, "wotic-menu__item--hover", row === target && row.usable);
    });
}

function closeMenu() {
    if (menu) {
        if (menu.element.parentElement) {
            menu.element.parentElement.removeChild(menu.element);
        }
        menu = null;
    }
}

function renderMenu() {
    const element = menu.element;
    const intCD = menu.button.woticIntCD;
    const entry = sources[String(intCD)];
    if (!entry) {
        closeMenu();
        return;
    }
    const keepScroll = menu.list ? menu.list.scrollTop : 0;
    while (element.firstChild) {
        element.removeChild(element.firstChild);
    }
    element.appendChild(div("wotic-menu__header", `Take ${entry.name} from:`));
    if (entry.inDepot > 0) {
        element.appendChild(div("wotic-menu__note",
            `${entry.inDepot} in your depot: you can also just select the card.`));
    }
    const body = div("wotic-menu__body");
    const list = div("wotic-menu__list");
    const bar = div("wotic-menu__bar wotic-menu__bar--hidden");
    const thumb = div("wotic-menu__thumb");
    bar.appendChild(thumb);
    bar.addEventListener("mousedown", startDrag);
    body.appendChild(list);
    body.appendChild(bar);
    element.appendChild(body);
    menu.list = list;
    menu.bar = bar;
    menu.thumb = thumb;
    menu.rows = entry.sources.map((source) => {
        const usable = !source.blocked && !busy;
        const item = div(usable ? "wotic-menu__item" : "wotic-menu__item wotic-menu__item--blocked");
        item.appendChild(div("wotic-menu__tank", source.tank));
        let detail = source.blocked || `setup ${source.setup}, slot ${source.slot}`;
        if (!source.blocked && source.switch) {
            detail += " (switched back afterwards)";
        }
        item.appendChild(div("wotic-menu__detail", detail));
        list.appendChild(item);
        return { element: item, source, intCD, usable };
    });
    list.scrollTop = keepScroll;
}

function placeMenu() {
    if (!menu) {
        return;
    }
    const element = menu.element;
    const anchor = menu.button.getBoundingClientRect();
    const box = element.getBoundingClientRect();
    let left = anchor.right - box.width;
    let top = anchor.bottom + 4;
    if (top + box.height > window.innerHeight - 4) {
        top = Math.max(4, anchor.top - box.height - 4);
    }
    left = Math.max(4, Math.min(left, window.innerWidth - box.width - 4));
    element.style.left = `${left}px`;
    element.style.top = `${top}px`;
    updateThumb();
}

function take(intCD, vehicleInvID) {
    const current = model.model;
    closeMenu();
    if (busy || !current || typeof current.onTake !== "function") {
        return;
    }
    current.onTake({ intCD, vehicleInvID });
}

// --- model ------------------------------------------------------------------------------

function readModel() {
    const current = model.model;
    if (!current) {
        return;
    }
    const text = current.sources || "{}";
    const nextBusy = Boolean(current.busy);
    if (text === sourcesText && nextBusy === busy) {
        return;
    }
    if (text !== sourcesText) {
        try {
            sources = JSON.parse(text);
        } catch (error) {
            sources = {};
            log(`could not read the data: ${error}`);
        }
        sourcesText = text;
    }
    busy = nextBusy;
    refresh();
    if (menu) {
        renderMenu();
        placeMenu();
    }
}

engine.whenReady.then(() => {
    log(`script loaded (model ${model.model ? "found" : "NOT found"})`);
    model.onUpdate(readModel);
    model.subscribe();
    readModel();
    const observer = new MutationObserver(onPageChanged);
    observer.observe(document.body, { childList: true, subtree: true });
    // Fallback in case a data-change notification is missed.
    const poll = setInterval(readModel, 1000);
    document.addEventListener("mousedown", closeMenu);
    document.addEventListener("wheel", closeMenu);
    // Dragging the scrollbar may leave the dropdown while the button is held.
    document.addEventListener("mousemove", moveDrag);
    document.addEventListener("mouseup", endDrag);
    window.addEventListener("unload", () => {
        observer.disconnect();
        clearInterval(poll);
        model.unsubscribe();
    });
    queueRefresh();
});
