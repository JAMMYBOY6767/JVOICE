import pytest

from jammyvoice.holodeck import HoloError
from jammyvoice.holodeck.source import Candidate, Sketchfab


def hit(uid, name, faces=100_000, glb=5 * 1024 * 1024, gltf=None, license="CC Attribution"):
    arch = {"glb": {"size": glb}} if glb else {}
    if gltf:
        arch["gltf"] = {"size": gltf}
    return {"uid": uid, "name": name, "faceCount": faces, "archives": arch, "license": {"label": license},
            "user": {"displayName": "maker"}, "viewerUrl": f"https://sketchfab.com/3d-models/x-{uid}",
            "thumbnails": {"images": [{"url": "https://media.sketchfab.com/t.jpeg", "width": 256}]}}


class FakeHttp:
    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, url, token=None):
        self.calls.append((url, token))
        for prefix, resp in self.routes.items():
            if url.startswith(prefix):
                return resp
        raise AssertionError(url)


SEARCH = "https://api.sketchfab.com/v3/search"
UID = "75c731548e4b42ad9d376e0342b5ef9c"
DL = "https://api.sketchfab.com/v3/models/"


def sf(routes, token="k", stream=None):
    return Sketchfab(lambda: token, http=FakeHttp(routes), stream=stream or (lambda *a: None))


def test_search_filters_over_budget_and_unrelated():
    s = sf({SEARCH: (200, {"results": [
        hit("a", "Jet Engine", faces=600_000),           # too many faces
        hit("b", "Turbofan Jet Engine"),
        hit("c", "Cute cat"),                             # shares no word with the query
        hit("d", "jet engine", glb=161_000_000),         # too big to download
        hit("e", "Jet engine cutaway", glb=None, gltf=20 * 1024 * 1024),
    ]})})
    got = s.search("a jet engine")
    assert [c.uid for c in got] == ["b", "e"]
    assert got[0] == Candidate("b", "Turbofan Jet Engine", "maker", "CC Attribution", 100_000, 5.0,
                               "https://media.sketchfab.com/t.jpeg", "https://sketchfab.com/3d-models/x-b")
    url = s.http.calls[0][0]
    assert "downloadable=true" in url and "q=a+jet+engine" in url and s.http.calls[0][1] is None


def test_nothing_light_enough():
    s = sf({SEARCH: (200, {"results": [hit("a", "Jet Engine", faces=900_000)]})})
    with pytest.raises(HoloError) as e:
        s.search("jet engine")
    assert e.value.message == "I couldn't find a model of jet engine light enough for this laptop"


def test_download_requires_token(tmp_path):
    s = sf({}, token=None)
    with pytest.raises(HoloError) as e:
        s.download(Candidate(UID, "x", "m", "l", 1, 1.0, "", ""), tmp_path)
    assert e.value.message == "Downloading needs your Sketchfab key. Add it in Jarvis's Settings under Holodeck"


def test_download_prefers_glb_and_checks_host(tmp_path):
    got = []
    s = sf({DL: (200, {"glb": {"url": "https://sketchfab-prod-media.s3.amazonaws.com/a.glb?sig=1", "size": 5},
                       "gltf": {"url": "https://sketchfab-prod-media.s3.amazonaws.com/a.zip", "size": 5}})},
           stream=lambda url, dest, cap: got.append((url, dest, cap)) or dest.write_bytes(b"glTF"))
    out = s.download(Candidate(UID, "x", "m", "l", 1, 1.0, "", ""), tmp_path)
    assert out == tmp_path / f"{UID}.glb" and got[0][2] == 60 * 1024 * 1024
    assert s.http.calls[0] == (DL + UID + "/download", "k")
    evil = sf({DL: (200, {"glb": {"url": "https://evil.example/x.glb", "size": 5}})})
    with pytest.raises(HoloError):
        evil.download(Candidate(UID, "x", "m", "l", 1, 1.0, "", ""), tmp_path)


def test_download_size_cap(tmp_path):
    from jammyvoice.holodeck.source import stream_to

    class Body:
        def __init__(self):
            self.n = 0

        def read(self, k):
            self.n += 1
            return b"x" * k if self.n < 100 else b""

    dest = tmp_path / "big.glb"
    with pytest.raises(HoloError):
        stream_to(Body(), dest, cap=3 * 1024 * 1024)
    assert not dest.exists()
