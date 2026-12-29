"""Traditional time-grid guide. Programme gaps remain explicitly unknown."""
import time
from datetime import datetime

STEP = 1800
SLOTS = 4
ROWS = 6
GUIDE_DAYS = 7


def timeline_cells(programmes, start, end):
    """Clip real schedule intervals to the viewing window and mark gaps."""
    cells = []
    cursor = start
    for p in sorted(programmes or [], key=lambda x: x.get("start", 0)):
        a, b = max(start, cursor, p["start"]), min(end, p["stop"])
        if b <= a:
            continue
        if a > cursor:
            cells.append((cursor, a, "", False))
        cells.append((a, b, str(p.get("title") or "Programme title unavailable"), True))
        cursor = b
    if cursor < end:
        cells.append((cursor, end, "", False))
    return cells


def selected_cell(cells, at):
    return next((i for i, c in enumerate(cells) if c[0] <= at < c[1]), -1)


def show_grid(items, title, metadata, schedules, health, favorites, white, selected_key=""):
    """Display a remote-controlled guide using persistent controls to avoid scroll flicker."""
    import xbmcgui
    from smartlibrary import group_id
    from epg_guide import clean_guide_text

    class Guide(xbmcgui.WindowDialog):
        def __init__(self):
            self.row = next((i for i, item in enumerate(items) if group_id(item) == selected_key), 0)
            self.slot = 0
            self.start = int(time.time() // STEP) * STEP
            self.initial = self.start
            self.result = ("close", None)
            self.controls = []
            self.row_views = []
            self.time_labels = []
            self.page = 0
            self.timeline_key = None
            self.timeline_cache = {}
            self.scale_x = self.getWidth() / 1280.0
            self.scale_y = self.getHeight() / 720.0
            self.render()

        def coords(self, x, y, w, h):
            return (int(x * self.scale_x), int(y * self.scale_y),
                    max(1, int(w * self.scale_x)), max(1, int(h * self.scale_y)))

        def panel(self, x, y, w, h, color):
            control = xbmcgui.ControlImage(*self.coords(x, y, w, h), white,
                                           colorDiffuse=color)
            self.controls.append(control)
            return control

        def label(self, x, y, w, h, value, color="FFEAF4FF", font="font13"):
            control = xbmcgui.ControlLabel(*self.coords(x, y, w, h), str(value),
                                           font=font, textColor=color, alignment=4)
            self.controls.append(control)
            return control

        def image(self, x, y, w, h, path):
            control = xbmcgui.ControlImage(*self.coords(x, y, w, h), path, aspectRatio=2)
            self.controls.append(control)
            return control

        def set_geometry(self, control, x, y, w, h):
            px, py, pw, ph = self.coords(x, y, w, h)
            control.setPosition(px, py)
            control.setWidth(pw)
            control.setHeight(ph)

        def render(self):
            """Create the guide controls once; later movement only updates their values."""
            self.panel(0, 0, 1280, 720, "FF081524")
            self.label(35, 15, 450, 55, "AIRx  |  CABLE GUIDE", "FF39BFFF", "font37")
            self.label(550, 20, 700, 45, "POWERED BY KODI    •    " + title, "FFE7B94E")
            self.label(35, 82, 300, 40, "CHANNEL / LAST STATUS", "FFE7B94E")
            for slot in range(SLOTS):
                x = 338 + slot * 226
                self.panel(x, 82, 222, 40, "FF143A58")
                self.time_labels.append(self.label(
                    x + 10, 82, 202, 40, "", "FFEAF4FF"))

            for row in range(ROWS):
                y = 128 + row * 82
                self.row_views.append({
                    "background": self.panel(30, y, 302, 78, "FF102A40"),
                    "number": self.label(39, y + 6, 44, 32, "", "FFE7B94E"),
                    "logo": self.image(84, y + 10, 55, 55, white),
                    "name": self.label(145, y + 4, 180, 36, "", "FFFFFFFF"),
                    "state": self.label(145, y + 40, 180, 28, "", "FFE7B94E"),
                    "cells": []
                })

            self.label(35, 630, 1205, 34,
                       "▲ ▼ Channels     ◀ ▶ Time     OK Watch     INFO Details     MENU Views / Refresh     BACK Exit",
                       "FFE7B94E")
            self.label(35, 665, 1205, 30,
                       "Channel metadata is always local; programme times appear only when supplied.  "
                       + str(len(items)) + " channels", "FF9BB8CC")
            self.addControls(self.controls)
            self.refresh_rows()

        def add_programme_cell(self, view, y):
            background = xbmcgui.ControlImage(
                *self.coords(338, y, 1, 78), white, colorDiffuse="FF183A51")
            text = xbmcgui.ControlLabel(
                *self.coords(338, y + 4, 1, 70), "",
                font="font13", textColor="FFEAF4FF", alignment=4)
            self.addControl(background)
            self.addControl(text)
            view["cells"].append((background, text))

        def refresh_rows(self):
            """Update channel rows and programme cells in place; never clear/re-add the screen."""
            self.page = (self.row // ROWS) * ROWS
            at = self.start + self.slot * STEP
            end = self.start + SLOTS * STEP
            window = (self.page, self.start)
            if window != self.timeline_key:
                self.timeline_key = window
                self.timeline_cache.clear()

            for slot, time_label in enumerate(self.time_labels):
                time_label.setLabel(
                    datetime.fromtimestamp(self.start + slot * STEP)
                    .strftime("%a %I:%M %p").lstrip("0"))

            for slot, view in enumerate(self.row_views):
                index = self.page + slot
                if index >= len(items):
                    for control in (view["background"], view["number"], view["logo"],
                                    view["name"], view["state"]):
                        control.setVisible(False)
                    for background, text in view["cells"]:
                        background.setVisible(False)
                        text.setVisible(False)
                    continue

                item = items[index]
                y = 128 + slot * 82
                key = group_id(item)
                meta = metadata(item)
                active = index == self.row

                for control in (view["background"], view["number"], view["logo"],
                                view["name"], view["state"]):
                    control.setVisible(True)

                view["background"].setColorDiffuse(
                    "FF1B4564" if active else "FF102A40")
                view["number"].setLabel("%03d" % (index + 1))
                logo = meta.get("logo") or white
                if view.get("logo_path") != logo:
                    view["logo"].setImage(logo)
                    view["logo_path"] = logo
                name = ("★ " if key in favorites else "") + meta["name"]
                view["name"].setLabel(name)

                state = health.get(key, {}).get("state", "Not tested")
                if state not in ("Played", "Unavailable"):
                    state = "Not tested"
                state_color = {
                    "Played": "FF57D996",
                    "Unavailable": "FFFF8080",
                    "Not tested": "FFE7B94E"
                }[state]
                view["state"].setLabel(state, textColor=state_color)

                if key not in self.timeline_cache:
                    self.timeline_cache[key] = timeline_cells(schedules(item), self.start, end)
                cells = self.timeline_cache[key]
                chosen = selected_cell(cells, at) if active else -1

                while len(view["cells"]) < len(cells):
                    self.add_programme_cell(view, y)

                for j, (a, b, programme, known) in enumerate(cells):
                    background, text = view["cells"][j]
                    left = 338 + int(904 * (a - self.start) / (end - self.start))
                    right = 338 + int(904 * (b - self.start) / (end - self.start))
                    width = max(1, right - left - 3)
                    focus = j == chosen
                    self.set_geometry(background, left, y, width, 78)
                    background.setColorDiffuse(
                        "FFE7B94E" if focus else "FF183A51" if known else "FF112639")
                    background.setVisible(True)

                    if width > 45:
                        label_text = clean_guide_text(programme) if known else "Schedule unavailable"
                        if not known and len(cells) == 1:
                            extra = " • ".join(v for v in (
                                meta.get("network"), meta.get("genre"),
                                meta.get("location") or meta.get("country")) if v)
                            label_text = (extra + "  |  " if extra else "") + "Schedule unavailable"
                        self.set_geometry(text, left + 8, y + 4, max(1, width - 16), 70)
                        text.setLabel(label_text, textColor="FF081524" if focus else "FFEAF4FF")
                        text.setVisible(True)
                    else:
                        text.setVisible(False)

                for background, text in view["cells"][len(cells):]:
                    background.setVisible(False)
                    text.setVisible(False)

        def onAction(self, action):
            a = action.getId()
            if a in (9, 10, 92):
                self.close()
                return
            if a in (7, 11, 117):
                if a == 117:
                    self.result = ("menu", self.row if items else None)
                elif items:
                    self.result = ("watch" if a == 7 else "details", self.row)
                else:
                    return
                self.close()
                return
            if a in (3, 4, 5, 6) and items:
                delta = {3: -1, 4: 1, 5: -ROWS, 6: ROWS}[a]
                self.row = max(0, min(len(items) - 1, self.row + delta))
            elif a in (1, 2):
                self.slot += -1 if a == 1 else 1
                if self.slot < 0:
                    self.start = max(self.initial, self.start - STEP * SLOTS)
                    self.slot = SLOTS - 1 if self.start > self.initial else 0
                elif self.slot >= SLOTS:
                    self.start = min(self.initial + GUIDE_DAYS * 24 * 3600 - STEP * SLOTS, self.start + STEP * SLOTS)
                    self.slot = 0
            else:
                return
            self.refresh_rows()

    dialog = Guide()
    dialog.doModal()
    return dialog.result
