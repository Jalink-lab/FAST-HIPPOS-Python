"""A FLIM series in a .lif without a LAS X fit: the FAST FLIM images that LAS X makes of it become the readouts."""

import xml.etree.ElementTree as ET

import numpy as np

from fast_hippos import io


class FakeImage:
    def __init__(self, path, sizes, data=None, is_flim=False):
        self.path, self.sizes, self.data, self.is_flim = path, sizes, data, is_flim
        self.dtype = np.float16
        self.xml_element = ET.fromstring("<Image/>")

    def frame(self, **at):
        return self.data[at.get("T", 0), at.get("C", 0)] if "C" in self.sizes else self.data[at.get("T", 0), 0]


def fake_lif(fitted=False):
    t, y, x = 3, 4, 5
    rng = np.random.default_rng(0)
    raw = FakeImage("cells", {"T": t, "C": 2, "Y": y, "X": x}, rng.integers(0, 255, (t, 2, y, x)).astype(np.uint8))
    photons = rng.integers(10, 100, (t, 2, y, x)).astype(np.float16)
    arrival = np.stack([np.full((t, y, x), 3.5), np.full((t, y, x), 4.0)], axis=1).astype(np.float16)
    images = [raw, FakeImage("cells/FLIM", {"T": t, "C": 2, "Y": y, "X": x, "H": 8}, is_flim=True),
              FakeImage("cells/FLIM/Intensity", {"T": t, "C": 2, "Y": y, "X": x}, photons),
              FakeImage("cells/FLIM/Fast Flim", {"T": t, "C": 2, "Y": y, "X": x}, arrival)]
    if fitted:
        for k in (1, 2):
            images += [FakeImage(f"cells/FLIM/FlimIntensitySum 1 ch{k}", {"T": t, "Y": y, "X": x}, photons[:, k - 1 : k]),
                       FakeImage(f"cells/FLIM/FlimMeanPhotonArivalTime 1 ch{k}", {"T": t, "Y": y, "X": x}, arrival[:, k - 1 : k] - 1)]
    return type("Lif", (), {"images": images})(), raw, photons, arrival


def test_an_unfitted_series_has_fast_flim_readouts():
    lif, raw, photons, arrival = fake_lif()
    fits = io.lif_fits(lif, raw)
    assert [(f["channel"], f["fast_flim"], f["taus"]) for f in fits] == [(1, True, []), (2, True, [])]
    data = io._with_fit(io._lif_tile(raw, 0), fits, 0)
    extra = io._fit_extra(fits, 2, raw.dtype)["flim_fit"]
    assert all("image_c" not in f and "photons_image" not in f for f in extra)
    for f, k in zip(extra, (0, 1), strict=True):
        p, w = data[:, f["photons"] - 1], data[:, f["weighted"] - 1]
        assert np.allclose(p, photons[:, k]) and np.allclose(w / p, arrival[:, k])


def test_a_fit_goes_before_fast_flim():
    lif, raw, *_ = fake_lif(fitted=True)
    fits = io.lif_fits(lif, raw)
    assert len(fits) == 2 and not any(f.get("fast_flim") for f in fits)


def test_bidirectional_scanning_from_the_metadata():
    def image(xml):
        img = FakeImage("cells", {"T": 1, "C": 1, "Y": 2, "X": 2})
        img.xml_element = ET.fromstring(xml)
        return img

    setting = '<Attachment><ATLConfocalSettingDefinition ScanDirectionX="{}" ScanDirectionXName="{}"/>{}</Attachment>'
    autofocus = '<LDM_Block_Sequential><Attachment><ATLConfocalSettingDefinition ScanDirectionX="2"/></Attachment></LDM_Block_Sequential>'
    uni = f'<Element><Data><Image>{setting.format(1, "Unidirectional", autofocus)}</Image></Data></Element>'
    bi = f'<Element><Data><Image>{setting.format(2, "Bidirectional", "")}</Image></Data></Element>'
    assert not io.lif_bidirectional(image(uni))  # (the autofocus block is scanned bidirectionally: not the image)
    assert io.lif_bidirectional(image(bi))
    assert not io.lif_bidirectional(image("<Element/>"))
