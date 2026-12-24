"""Checks of the settings against the input images, before a run starts (metadata only, so it takes seconds).

A run that would fail halfway, e.g. on a channel that an image does not have, stops at once with a list of all
problems and where to fix them, instead of after minutes of work with a traceback.
"""

from __future__ import annotations

from pathlib import Path

from .config import Modality, Settings
from .io import NO_SCREENING, has_series, image_info, image_name, safe_name


class SettingsError(ValueError):
    """The settings do not fit the input; the message lists all problems, one per line."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


# image types that read a second channel (the one after input.intensity_channel)
TWO_CHANNELS = {Modality.TCSPC: "the second lifetime component", Modality.FAST_FLIM: "the lifetime",
                Modality.TAU_CONTRAST: "the lifetime", Modality.RATIO: "the denominator"}


def _no_screening(path: Path, fmt: str) -> str:
    return (f"{path.name}: screening is only available for Leica data (.lif, or TIFFs and tiles exported from LAS X), "
            f"not for {NO_SCREENING[fmt]} files. Turn off Screen for hits (Screening).")


def screening_problems(settings: Settings) -> list[str]:
    """For a re-analysis, which does not run check_inputs: screening switched on for images that do not support it."""
    if not settings.screening.enabled:
        return []
    out = []
    for f in settings.input.files:
        path = Path(f)
        if path.is_file() and path.suffix.lower() in (".czi", ".tif", ".tiff"):
            fmt = image_info(path)[0].get("format")
            if fmt in NO_SCREENING:
                out.append(_no_screening(path, fmt))
    return out


def check_inputs(settings: Settings, samples: bool = False, only: dict[str, list[int]] | None = None) -> list[str]:
    """All problems found, as readable sentences; empty if the run can start. samples: every image is a sample in a
    folder of its own (the window, run-samples), so images of the same name do not share a result folder. only: for a
    file with series, which of them will be analyzed ({file: [series]}; the ticked rows of the window)."""
    s_in, seg, ev = settings.input, settings.segmentation, settings.events
    problems: list[str] = []
    if not s_in.files:
        problems.append("No images selected (Input data).")
    if s_in.experiment and Path(s_in.output).resolve() == Path(s_in.experiment).resolve():
        problems.append("The output folder is the experiment folder: give each sample its own output folder inside it "
                        "(Input data).")
    positions_file = settings.screening.stage_positions_file
    lif = Path(positions_file) if positions_file and Path(positions_file).suffix.lower() == ".lif" else None
    folders: dict[str, str] = {}  # result folder (lower case) -> the image that gets it
    n_images = 0
    for f in s_in.files:
        path = Path(f)
        if not path.exists():
            problems.append(f"Image not found: {path}")
            continue
        try:
            infos = image_info(path, lif)
        except Exception as e:  # noqa: BLE001 - reported to the user
            problems.append(f"{path.name} cannot be read: {e}")
            continue
        if settings.screening.enabled and infos and infos[0].get("format") in NO_SCREENING:
            problems.append(_no_screening(path, infos[0]["format"]))
        n_series = len(infos)
        if has_series(path):
            chosen = s_in.series or (only or {}).get(str(path))
            infos = [infos[i] for i in chosen if 0 <= i < len(infos)] if chosen else [i for i in infos if not i.get("hidden")]
        for info in infos:
            # the image name as the analysis gives it, and so the name of its result folder
            name = image_name(path, info, n_series)
            label = path.name if len(infos) == 1 else f"{path.name} ({info['name']})"
            if s_in.modality == Modality.TCSPC and info.get("flim") and not info.get("fits"):
                problems.append(f"{path.name} ({info['name']}) holds FLIM data without a LAS X fit or FAST FLIM images: fit it in LAS X and save "
                                "the file, or leave this image out (Input data).")
                continue
            key = safe_name(name).lower()
            if key in folders and not samples:
                problems.append(f"{label} and {folders[key]} would share the result folder '{safe_name(name)}': rename one "
                                "of them (Input data).")
            folders.setdefault(key, label)
            n_images += 1
            problems += _check_image(label, info, settings.for_image(name), own="events" in settings.image.get(name, {}))
            problems += _check_readout_file(path, info, settings)
    if seg.method == "labelmap" and (seg.labelmap is None or not Path(seg.labelmap).exists()):
        problems.append(f"Label image not found: {seg.labelmap} (Cell segmentation)." if seg.labelmap
                        else "No label image chosen (Cell segmentation).")
    if seg.classifier is not None and not Path(seg.classifier).exists():
        problems.append(f"Nuclei classifier not found: {seg.classifier} (Cell segmentation, advanced).")
    sc = settings.screening
    if sc.enabled and sc.stage_positions_file is not None and not Path(sc.stage_positions_file).exists():
        problems.append(f"Stage positions file not found: {sc.stage_positions_file} (Screening).")
    if (sc.enabled and sc.stage_positions_file is not None and Path(sc.stage_positions_file).exists()
            and Path(sc.stage_positions_file).suffix.lower() != ".lif"):
        from .stage import read_positions_file

        try:
            n_pos = len(read_positions_file(Path(sc.stage_positions_file)))
            if n_images and n_pos < n_images:
                problems.append(f"The stage positions file has {n_pos} position{'s' if n_pos != 1 else ''} for "
                                f"{n_images} images: give X and Y for every image (Screening, advanced).")
        except ValueError as e:
            problems.append(f"Stage positions file: {e} (Screening, advanced).")
    if sc.enabled and sc.manual_hits is not None and not Path(sc.manual_hits).exists():
        problems.append(f"Hand-picked hits file not found: {sc.manual_hits} (Screening, advanced).")
    if s_in.modality == Modality.FD_FLIM and (settings.fdflim.reference is None or not Path(settings.fdflim.reference).exists()):
        problems.append("Frequency-domain FLIM needs a reference phase stack (Images, advanced).")
    for image, where in [(None, "Stimulation and calibration")] + [(n, f"own settings of {n}") for n in settings.image]:
        e = settings.for_image(image).events if image else ev
        if (not e.baseline_only and e.stimulation_frame is not None and e.calibration_frame is not None
                and e.calibration_frame <= e.stimulation_frame):
            problems.append(f"The calibration frame ({e.calibration_frame}) must come after the stimulation frame "
                            f"({e.stimulation_frame}) ({where}).")
    return problems + _check_readouts(settings)


def _check_readouts(settings: Settings) -> list[str]:
    """The FLIM readouts: names that differ, frames in the right order, and hit criteria on readouts that are analyzed."""
    problems, ev, sc = [], settings.events, settings.screening
    used = [r for r in settings.input.readouts if r.use]
    names = [r.name.strip() or f"ch{r.channel}" for r in used]
    for name in dict.fromkeys(names):
        if [safe_name(n).lower() for n in names].count(safe_name(name).lower()) > 1:
            problems.append(f"Two FLIM readouts are named {name}: give each its own name (Input data).")
            break
    for r, name in zip(used, names, strict=True):
        if "." in name:
            problems.append(f"The name of a FLIM readout cannot have a point in it: {name} (Input data).")
        stim = r.stimulation_frame if r.stimulation_frame is not None else ev.stimulation_frame
        cal = r.calibration_frame if r.calibration_frame is not None else ev.calibration_frame
        own = r.stimulation_frame is not None or r.calibration_frame is not None
        if own and not ev.baseline_only and not ev.no_calibration and stim is not None and cal is not None and cal <= stim:
            problems.append(f"The calibration frame ({cal}) must come after the stimulation frame ({stim}) (readout {name}, Input data).")
    if used and sc.enabled and not sc.manual_hits:
        asked = {m.rpartition(".")[0] for c in sc.criteria for m in (c.metric, c.metric2) if m and "." in m}
        for name in sorted(asked - set(names)):
            problems.append(f"A hit criterion uses the readout {name}, which is not analyzed (it analyzes {', '.join(names)}; Screening).")
    return problems


def _check_readout_file(path: Path, info: dict, settings: Settings) -> list[str]:
    """A fitted TIFF linked to this image as its second readout: there, a fitted TIFF, and the same frames and size."""
    from .pipeline import readout_file_for

    linked = readout_file_for(settings, path)
    if linked is None:
        return []
    other = Path(linked)
    where = f"the readout linked to {path.name} (Input data)"
    if path.suffix.lower() not in (".tif", ".tiff"):
        return [f"Only a fitted TIFF can have a readout file linked to it, not {path.name} (Input data)."]
    if not other.exists():
        return [f"Readout file not found: {other}, {where}."]
    try:
        theirs = image_info(other)[0]
    except Exception as e:  # noqa: BLE001 - reported to the user
        return [f"{other.name} cannot be read: {e} ({where})."]
    problems = []
    if (theirs["frames"], theirs.get("width"), theirs.get("height")) != (info["frames"], info.get("width"), info.get("height")):
        problems.append(f"{other.name} has {theirs['frames']} frames of {theirs.get('width')} x {theirs.get('height')} pixels, "
                        f"{path.name} {info['frames']} of {info.get('width')} x {info.get('height')}: they must be the same "
                        f"image ({where}).")
    c = settings.input.intensity_channel
    if theirs["channels"] < c + 1:
        problems.append(f"{other.name} has {theirs['channels']} channel(s): its two fitted components must be in channels "
                        f"{c} and {c + 1}, as in {path.name} ({where}).")
    return problems


def _check_image(name: str, info: dict, settings: Settings, own: bool = False) -> list[str]:
    """Problems of one image; settings: those of this image (Settings.for_image), own: it has its own stimulation settings."""
    s_in, seg, ev = settings.input, settings.segmentation, settings.events
    n_ch, n_fr, out = info["channels"], info["frames"], []
    have = f"{name} has {n_ch} channel{'s' if n_ch != 1 else ''}"
    c = s_in.intensity_channel
    if not 1 <= c <= n_ch:
        out.append(f"{have}, but the first FLIM / ratio channel is set to {c} (Images, advanced).")
    elif s_in.modality in TWO_CHANNELS and c + 1 > n_ch:
        out.append(f"{have}, but '{s_in.modality}' needs channel {c + 1} for {TWO_CHANNELS[s_in.modality]} "
                   f"(the channel after the first FLIM channel {c}) (Input data: data type).")
    if s_in.additional_channel is not None and not 1 <= s_in.additional_channel <= n_ch:
        out.append(f"{have}, but the additional channel is set to {s_in.additional_channel} (Input data: additional channel).")
    if seg.channel is not None and not 1 <= seg.channel <= n_ch:
        out.append(f"{have}, but the segmentation channel is set to {seg.channel} (Cell segmentation, advanced).")
    frames = n_fr - (1 if s_in.remove_last_frame and n_fr > 1 else 0)
    if not ev.baseline_only:
        for label, f in (("stimulation", ev.stimulation_frame), ("calibration", ev.calibration_frame)):
            if f is not None and not 0 <= f < frames:
                out.append(f"{name} has {frames} frames (0–{frames - 1}), but the {label} frame is set to {f} "
                           + ("(its own settings, under Stimulation and calibration)." if own else "(Stimulation and calibration)."))
    for label, f in (("first", seg.start_frame), ("last", seg.end_frame)):
        if f is not None and not 0 <= f < frames:
            out.append(f"{name} has {frames} frames, but the {label} projection frame is set to {f} (Cell segmentation, advanced).")
    return out
