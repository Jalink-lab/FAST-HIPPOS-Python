"""The reference pages of the manual, generated from the program itself (the labels and hover texts of the FAST-HIPPOS
window, the metrics), so that they always match the version they describe.

    python tools/manual/gen_reference.py
"""

import html
from pathlib import Path

from fast_hippos import gui
from fast_hippos.config import CELL_MEASURES, METRICS, RENAMED_COLUMNS, metric_label

REF = Path(__file__).resolve().parents[2] / "manual" / "reference"


def value(v) -> str:
    if v is None or v == "" or v == []:
        return "*empty*"
    if isinstance(v, bool):
        return "on" if v else "off"
    return f"`{v}`"


def field_html(f: dict) -> str:
    choices = f.get("choices")
    extra = ""
    if isinstance(choices, dict):
        extra = "<br><span class=\"fh-choices\">" + " · ".join(f"<code>{html.escape(str(k))}</code> {html.escape(str(v))}"
                                                            for k, v in choices.items()) + "</span>"
    default = value(f.get("default"))
    default = html.escape(default.strip("`")) if default.startswith("`") else default.replace("*", "")
    return (f'<tr data-search="{html.escape((f["label"] + " " + f["key"] + " " + f.get("tip", "")).lower())}">'
            f'<td><b>{html.escape(f["label"])}</b><br><code class="fh-key">{html.escape(f["key"])}</code></td>'
            f'<td>{html.escape(f.get("tip") or f.get("help") or "")}{extra}</td><td>{default}</td></tr>')


def settings_page() -> str:
    s = gui.schema()
    fields = {f["key"]: f for sec in s["sections"] for f in sec["fields"]}
    out = ["---", "title: All settings", "---", "", "# All settings", "",
           ("Every setting of the FAST-HIPPOS window, in the order of the window: first the settings that are always shown, "
           "then those under *Advanced settings*. The second line of each name is how the setting is written in a settings "
           "file (`[section] key = value`, see [Settings files and the command line](command-line.md)). The texts are the "
           "same as the hover texts in the window."), "",
           '<input id="fh-filter" class="fh-filter" type="search" placeholder="Filter the settings, e.g. calibration, rgn, cellpose…">', ""]
    for card in s["layout"]:
        out += [f"## {card['title']}", ""]
        groups = [("Always shown", card["basic"])] + [(f"Advanced: {g['title']}", g["keys"]) for g in card["advanced"]]
        if card["title"] == "Input data":  # in the window: the name and label of each sample row
            groups.insert(1, ("Per image (the rows of the Images table)", gui.PER_SAMPLE))
        for title, keys in groups:
            keys = [k for k in keys if k in fields]
            if not keys:
                continue
            out += [f'<h3 class="fh-group">{html.escape(title)}</h3>',
                    '<table class="fh-settings"><thead><tr><th>Setting</th><th>What it does</th><th>Default</th></tr></thead><tbody>',
                    *[field_html(fields[k]) for k in keys], "</tbody></table>", ""]
    return "\n".join(out) + "\n"


def metrics_page() -> str:
    """The cell values: their names in the program, their columns in the files, and what they mean (from config)."""
    row = lambda k, meaning: f"| {metric_label(k) if ',' not in k else LABELS_OF.get(k, '')} | `{k}` | {meaning} |"
    head = ["| Name | Column in the files | Meaning |", "|---|---|---|"]
    out = ["---", "title: Cell values (metrics)", "---", "", "# Cell values (metrics)", "",
           ("FAST-HIPPOS measures these values for every cell. The program (the window, the dashboards and the overviews) "
            "shows them by their **name**, with the meaning as a tooltip; the files (`cells.tsv`, the hit lists, the "
            "settings and `screening_from_dashboard.toml`) use the **column**. *Lifetime* stands for the measured "
            "quantity: the ratio for ratio imaging, the intensity for intensity-only data."), "",
           ("A *response* is a change from the cell's own baseline; *during* means the value itself. The *response "
            "window* (Timing, in the dashboard and the window) decides which frames the mean values use; the peak "
            "values use the whole response, from the stimulation to the calibration."), "",
           "## Values of the response", "",
           ("Hit criteria and gates can use these, and they can sort the hits, colour the cells and be an axis of "
            "the scatter plots. With several FLIM readouts, the values of another readout are shown as "
            "*readout · name* (e.g. *cAMP · Peak response*) and are in the files as `readout.column`."), "", *head]
    out += [row(k, v) for k, v in METRICS.items()]
    out += ["", "## Measures of the cell", "",
            "From the segmentation. Hit criteria and gates can use these too.", "", *head]
    out += [row(k, OTHER_VALUES.get(k, v)) for k, v in CELL_MEASURES.items()]
    out += ["", "## Other columns of the tables", "",
            "In `cells.tsv` and in the Cells table of the dashboard; not for criteria.", "", *head]
    out += [row(k, v) for k, v in OTHER_VALUES.items() if k not in CELL_MEASURES]
    out += ["", "## Column names of earlier versions", "",
            ("Before version 0.1.0b3 the columns had other names. FAST-HIPPOS reads settings files and results of earlier "
             "versions with the new names (re-analyzing an image writes its tables with them); scripts of your own that "
             "read the tables need the new names."), "",
            "| Before 0.1.0b3 | Now |", "|---|---|"]
    out += [f"| `{old}` | `{new}` |" for old, new in RENAMED_COLUMNS.items()]
    return "\n".join(out) + "\n"


LABELS_OF = {"centroid_x_(px), centroid_y_(px)": "Centre x, y (px)", "position_x_(px), position_y_(px)": "Position x, y (px)",
             "stage_x_(m), stage_y_(m)": "Stage x, y (m)"}
OTHER_VALUES = {
    "area_(um2)": "Size of the cell in µm²: the area in pixels times the pixel size squared.",
    "mean_intensity": "Mean pixel value of the cell per frame, over the frames used for the segmentation, in the units "
        "of the image (photon counts or amplitudes). The *Minimum cell intensity* filter uses the same value.",
    "circularity": "4π · area / perimeter²: 1 for a circle, lower for irregular shapes.",
    "area_(px)": "Size of the cell in pixels.",
    "centroid_x_(px), centroid_y_(px)": "Centre of the cell in the image (pixels).",
    "position_x_(px), position_y_(px)": "The position used for the hit: the centre of the cell, or of its nucleus with a nuclei "
        "classifier (pixels).",
    "stage_x_(m), stage_y_(m)": "That position as a stage position (metres), as written to the .rgn files: in the frame of "
        "the LAS X Navigator (see [Back to the microscope](../guide/microscope.md#stage-coordinates-and-the-rgn-frame)).",
    "class_additional": "1 when the cell is positive for the additional channel (classification on), else 0.",
    "valid": "The cell passes the quality gates.",
    "hit": "The cell is a hit.",
    "response_rank": "Rank of the cell in the order of mean response (0 = lowest).",
}


if __name__ == "__main__":
    REF.mkdir(parents=True, exist_ok=True)
    (REF / "settings.md").write_text(settings_page(), encoding="utf-8")
    (REF / "metrics.md").write_text(metrics_page(), encoding="utf-8")
    print("written", REF)
