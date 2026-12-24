import struct
from pathlib import Path

import pytest

from jammyvoice.tools import cad as C
from jammyvoice.tools.cad import Cad, extract_code, find_openscad, problem_with, say_size, stl_size, title_of
from tests.shipped import SHIPPED_CONFIG

CLIP = """// title: Cable Clip
length = 40; // mm
cable = 6;   // cable diameter
difference() { cube([length, 12, 10]); translate([length/2, 6, -1]) cylinder(d=cable, h=12, $fn=48); }
"""


def _box(z, inside_out=False, size=(1, 1, 1)):
    v = [(x * size[0], y * size[1], z + h * size[2]) for h in (0, 1) for y in (0, 1) for x in (0, 1)]
    faces = [(0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
             (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5)]
    return "".join("facet normal 0 0 0\nouter loop\n" + "".join(
        "vertex %g %g %g\n" % v[i] for i in (f[::-1] if inside_out else f)) + "endloop\nendfacet\n" for f in faces)


def box_stl(x: float, y: float, z: float) -> str:
    """An ASCII STL of a solid box, x by y by z."""
    return "solid t\n" + _box(0, size=(x, y, z)) + "endsolid t\n"


class FakeOpenSCAD:
    """Stands in for openscad.com: 'renders' each file to a box, or fails the first few times."""

    def __init__(self, size=(40, 12, 10), fail=0, output="ERROR: Parser error in line 3: syntax error"):
        self.size, self.fail, self.output = size, fail, output
        self.runs: list[list[str]] = []
        self.opened: list[list[str]] = []

    def run(self, argv, timeout):
        self.runs.append(argv)
        if self.fail:
            self.fail -= 1
            return 1, self.output
        Path(argv[argv.index("-o") + 1]).write_text(box_stl(*self.size))
        return 0, "Total rendering time: 0:00:01"

    def open(self, argv):
        self.opened.append(argv)


def fake_cad(folder: Path, fake: FakeOpenSCAD, found=True, machina: Path | None = None) -> Cad:
    exes = (Path("C:/OpenSCAD/openscad.com"), Path("C:/OpenSCAD/openscad.exe"))
    return Cad(folder, runner=fake.run, opener=fake.open, finder=lambda _o: exes if found else None,
               machina_finder=lambda _o: machina)


# ---------- the pieces ----------
def test_code_comes_out_of_the_fence_with_its_title():
    reply = f"Here you go:\n```openscad\n{CLIP}```\nEnjoy."
    code = extract_code(reply)
    assert code.startswith("// title: Cable Clip") and "Enjoy" not in code and "```" not in code
    assert title_of(code, "x") == "Cable Clip"
    assert extract_code("cube(10);") == "cube(10);"  # unfenced: the whole reply
    assert title_of("cube(10);", "a 40 mm clip") == "a 40 mm clip"
    assert title_of("// title: ../../evil:name", "x") == "evil name"


@pytest.mark.parametrize("code", ["include <C:/Users/x/secret.scad>\ncube(1);", "use <MCAD/boxes.scad>",
                                  'import("C:/Users/x/a.stl");', 'surface(file = "C:/x.dat");', "   ", ""])
def test_code_that_reads_other_files_is_refused(code):
    assert problem_with(code)


def test_plain_code_is_fine():
    assert problem_with(CLIP) is None


def test_size_from_ascii_and_binary_stl(tmp_path):
    a = tmp_path / "a.stl"
    a.write_text(box_stl(40, 12, 10))
    assert stl_size(a) == (40, 12, 10)
    b = tmp_path / "b.stl"
    tri = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 20, 0, 0, 20, 5, 7.5, 0)
    b.write_bytes(b"solid but really binary".ljust(80, b" ") + struct.pack("<I", 1) + tri)
    assert stl_size(b) == (20, 5, 7.5)
    assert say_size((40, 12, 10)) == "40 by 12 by 10 millimetres"
    assert say_size((40.04, 6.5, 9.999)) == "40 by 6.5 by 10 millimetres"


def test_saving_never_overwrites_and_last_is_the_newest(tmp_path):
    import os

    cad = fake_cad(tmp_path / "3D", FakeOpenSCAD())
    assert cad.last() is None
    p1 = cad.save("Cable Clip", CLIP)
    p1.write_text("my own edit")
    p2 = cad.save("Cable Clip", CLIP)
    assert p1.name == "Cable Clip.scad" and p2.name == "Cable Clip (2).scad"
    assert p1.read_text() == "my own edit"
    for p in (p1, p2):
        p.with_suffix(".stl").write_text(box_stl(1, 1, 1))
    os.utime(p1, (p2.stat().st_mtime + 5,) * 2)  # you edited the first one in OpenSCAD since
    assert cad.last() == p1
    evil = cad.save("../../evil", "cube(1);")
    assert evil.parent == (tmp_path / "3D").resolve()


def test_a_scad_without_its_stl_is_not_a_model(tmp_path):
    import os

    cad = fake_cad(tmp_path, FakeOpenSCAD())
    glasses = cad.save("Smart Glasses", CLIP)
    glasses.with_suffix(".stl").write_text(box_stl(1, 1, 1))
    view = cad.save("Smart Glasses - Assembled", "include <Smart Glasses.scad>")
    os.utime(view, (glasses.stat().st_mtime + 5,) * 2)  # newer, but only a view of how it goes together
    assert cad.last() == glasses


def test_a_model_found_by_the_name_said(tmp_path):
    cad = fake_cad(tmp_path, FakeOpenSCAD())
    for name in ("Smart Glasses", "Cable Clip", "Smart Glasses Case"):
        cad.save(name, CLIP).with_suffix(".stl").write_text(box_stl(1, 1, 1))
    assert cad.named("the smart glasses").name == "Smart Glasses.scad"
    assert cad.named("smartglasses.scad file").name == "Smart Glasses.scad"
    assert cad.named("glasses case").name == "Smart Glasses Case.scad"
    assert cad.named("spaceship") is None


def test_render_reports_size_or_errors(tmp_path):
    fake = FakeOpenSCAD(fail=1)
    cad = fake_cad(tmp_path, fake)
    p = cad.save("Clip", CLIP)
    bad = cad.render(p)
    assert not bad.ok and "Parser error" in bad.errors
    good = cad.render(p)
    assert good.ok and good.size == (40, 12, 10) and good.stl == p.with_suffix(".stl").resolve()
    argv = fake.runs[-1]
    assert argv[0].endswith("openscad.com") and argv[1] == "-o" and argv[-1].endswith("Clip.scad")
    cad.open(p)
    assert fake.opened == [[str(Path("C:/OpenSCAD/openscad.exe")), str(p.resolve())]]


def test_flat_or_slow_renders_fail(tmp_path):
    flat = fake_cad(tmp_path, FakeOpenSCAD(size=(10, 10, 0)))
    assert "flat" in flat.render(flat.save("Flat", "square(10);")).errors

    def slow(argv, timeout):
        raise TimeoutError

    cad = Cad(tmp_path, runner=slow, finder=lambda _o: (Path("x.com"), Path("x.exe")))
    assert "took over" in cad.render(cad.save("Slow", "cube(1);")).errors


def test_finds_openscad_from_the_config_path(tmp_path, monkeypatch):
    for env in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432", "LOCALAPPDATA", "PATH"):
        monkeypatch.setenv(env, str(tmp_path / "nowhere"))
    assert find_openscad("") is None
    d = tmp_path / "My OpenSCAD"
    d.mkdir()
    (d / "openscad.exe").write_text("")
    (d / "openscad.com").write_text("")
    assert find_openscad(str(d / "openscad.exe")) == (d / "openscad.com", d / "openscad.exe")


def test_parts_open_in_machina_when_it_is_there(tmp_path):
    fake = FakeOpenSCAD()
    machina = Path("C:/jammycore/release/MACHINA.exe")
    cad = fake_cad(tmp_path, fake, machina=machina)
    p = cad.save("Clip", CLIP)
    assert cad.open(p) == "MACHINA"
    assert fake.opened == [[str(machina), str(p.resolve())]]
    assert fake_cad(tmp_path, fake).open(p) == "OpenSCAD"  # no MACHINA: OpenSCAD as before
    assert fake_cad(tmp_path, fake, found=False).open(p) is None
    with pytest.raises(ValueError):
        cad.open(tmp_path.parent / "elsewhere.scad")  # only files in the 3D folder


def test_finds_machina_from_the_config_or_not_at_all(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "nowhere"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    assert C.find_machina("") is None
    exe = tmp_path / "MACHINA" / "MACHINA.exe"
    exe.parent.mkdir()
    exe.write_text("")
    assert C.find_machina(str(exe)) == exe
    assert C.find_machina(str(exe.parent)) == exe
    built = tmp_path / "home" / "Desktop" / "APPS" / "jammycore" / "release" / "MACHINA.exe"
    built.parent.mkdir(parents=True)
    built.write_text("")
    assert C.find_machina("") == built
    assert C.find_machina("off") is None and C.find_machina(" OFF ") is None


# ---------- the runner: a launcher and the renderer it starts ----------
# Like openscad.com: a launcher that starts the real renderer, which holds the output pipe and outlives it.
LAUNCHER = ("import subprocess, sys, time\n"
            "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
            "print(kid.pid, flush=True)\n"
            "time.sleep(60)\n")


def _alive(pid: int) -> bool:
    import psutil

    try:
        return psutil.Process(pid).status() != psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return False


def test_a_render_past_its_time_is_stopped_with_what_it_started(tmp_path):
    import sys
    import time

    import psutil

    runner = C._Runner()
    before = {p.pid for p in psutil.process_iter()}
    t0 = time.monotonic()
    with pytest.raises(TimeoutError):
        runner([sys.executable, "-c", LAUNCHER], 2)
    assert time.monotonic() - t0 < 15  # not the 60 s the renderer would have taken
    time.sleep(0.5)
    spawned = [p for p in psutil.process_iter(["cmdline"]) if p.pid not in before
               and "time.sleep(60)" in " ".join(p.info["cmdline"] or [])]
    assert not [p for p in spawned if _alive(p.pid)]


def test_stop_ends_a_render_that_is_still_going():
    import sys
    import threading
    import time

    runner = C._Runner()
    got = []
    th = threading.Thread(target=lambda: got.append(runner([sys.executable, "-c", LAUNCHER], 60)))
    th.start()
    time.sleep(1.5)
    t0 = time.monotonic()
    runner.stop()
    th.join(15)
    assert not th.is_alive() and time.monotonic() - t0 < 15 and got and got[0][0] != 0


# ---------- the real OpenSCAD, when it's installed ----------
@pytest.mark.skipif(find_openscad() is None, reason="OpenSCAD isn't installed")
def test_real_openscad_renders_a_cube(tmp_path):
    cad = Cad(tmp_path, opener=lambda argv: pytest.fail("tests never open the OpenSCAD window"))
    r = cad.render(cad.save("Test Cube", "// title: Test Cube\nsize = 10; // mm\ncube([size, size, size]);\n"))
    assert r.ok, r.errors
    assert all(abs(v - 10) < 1e-3 for v in r.size)


# ---------- in the assistant ----------
def _assistant(tmp_path, fake: FakeOpenSCAD, replies: list[str], found=True):
    from tests.core.test_orchestrator import make

    a = make()
    a.cad = fake_cad(tmp_path / "Jarvis 3D", fake, found)
    asked = []

    async def senior(system, user, n=3000):
        asked.append((system, user))
        return replies.pop(0)

    a._ask_senior = senior
    return a, asked


async def _call(a, tool, args):
    return await a.registry.get(tool).run(a.registry.validate(tool, args))


async def test_make_writes_renders_and_opens_the_model(tmp_path):
    fake = FakeOpenSCAD()
    a, asked = _assistant(tmp_path, fake, [f"```openscad\n{CLIP}```"])
    a._last_heard = "make this: a 40 mm cable clip for a 6.5 mm cable"
    res = await _call(a, "model_3d", {"description": "a cable clip"})
    assert res.ok and res.say == "Here's your cable clip, sir: 40 by 12 by 10 millimetres. It's open in OpenSCAD."
    scad = tmp_path / "Jarvis 3D" / "Cable Clip.scad"
    assert scad.read_text() == CLIP and scad.with_suffix(".stl").is_file()
    assert res.data["size_mm"] == [40, 12, 10] and "length = 40" not in str(res.data)  # no code to the model
    assert asked[0][0] == C.SCAD_SYSTEM and "6.5 mm" in asked[0][1]  # the user's own words, sizes intact
    assert len(fake.opened) == 1 and fake.opened[0][-1].endswith("Cable Clip.scad")


async def test_a_render_error_goes_back_for_one_fix(tmp_path):
    fake = FakeOpenSCAD(fail=1)
    a, asked = _assistant(tmp_path, fake, ["```openscad\n// title: Hook\ncube(10\n```",
                                           "```openscad\n// title: Hook\ncube(10);\n```"])
    res = await _call(a, "model_3d", {"description": "a wall hook"})
    assert res.ok and len(asked) == 2
    assert "Parser error" in asked[1][1] and "cube(10\n" in asked[1][1]
    assert sorted(p.name for p in (tmp_path / "Jarvis 3D").iterdir()) == ["Hook.scad", "Hook.stl"]


async def test_a_reply_cut_off_mid_file_is_asked_again_shorter(tmp_path):
    fake = FakeOpenSCAD()
    a, asked = _assistant(tmp_path, fake, ["```openscad\n// title: Glasses\nmodule frame() {\n  cube([",
                                           "```openscad\n// title: Glasses\ncube([140, 45, 6]);\n```"])
    res = await _call(a, "model_3d", {"description": "smart glasses"})
    assert res.ok and len(fake.runs) == 1  # half a file never reaches OpenSCAD
    assert "cut off" in asked[1][1] and "cube([\n" not in asked[1][1]
    assert C.cut_off("```openscad\ncube(1);") and not C.cut_off("```openscad\ncube(1);\n```")


async def test_reading_other_files_is_never_rendered(tmp_path):
    fake = FakeOpenSCAD()
    a, asked = _assistant(tmp_path, fake, ['```openscad\nimport("C:/Users/me/secret.stl");\n```',
                                           '```openscad\nsurface(file="C:/x.dat");\n```'])
    res = await _call(a, "model_3d", {"description": "a copy of my file"})
    assert not res.ok and "wouldn't come out" in res.say
    assert fake.runs == [] and fake.opened == [] and "include, use, import or surface" in asked[1][1]
    assert not (tmp_path / "Jarvis 3D").exists() or not any((tmp_path / "Jarvis 3D").iterdir())


async def test_two_failures_leave_nothing_behind(tmp_path):
    fake = FakeOpenSCAD(fail=2)
    a, _ = _assistant(tmp_path, fake, ["```\ncube(\n```", "```\ncube(\n```"])
    res = await _call(a, "model_3d", {"description": "a box"})
    assert not res.ok and fake.opened == [] and not any((tmp_path / "Jarvis 3D").iterdir())


async def test_edit_changes_the_last_model_as_a_new_file(tmp_path):
    fake = FakeOpenSCAD(size=(40, 12, 20))
    taller = CLIP.replace("[length, 12, 10]", "[length, 12, 20]")
    a, asked = _assistant(tmp_path, fake, [f"```openscad\n{taller}```"])
    first = a.cad.save("Cable Clip", CLIP)
    first.with_suffix(".stl").write_text(box_stl(40, 12, 10))
    res = await _call(a, "model_3d_edit", {"change": "make it 10 mm taller"})
    assert res.ok and res.say == "Done, sir: the cable clip is now 40 by 12 by 20 millimetres. It's open in OpenSCAD."
    assert first.read_text() == CLIP  # the old one is kept
    assert (tmp_path / "Jarvis 3D" / "Cable Clip (2).scad").read_text() == taller
    system, user = asked[0]
    assert system == C.EDIT_SYSTEM and CLIP.strip() in user and "make it 10 mm taller" in user


async def test_a_part_made_is_shown_in_machina(tmp_path):
    fake = FakeOpenSCAD()
    a, _ = _assistant(tmp_path, fake, [f"```openscad\n{CLIP}```"])
    a.cad = fake_cad(tmp_path / "Jarvis 3D", fake, machina=Path("C:/x/MACHINA.exe"))
    res = await _call(a, "model_3d", {"description": "a cable clip"})
    assert res.ok and res.say.endswith("It's open in MACHINA.")
    assert fake.opened[0][0].endswith("MACHINA.exe") and fake.opened[0][1].endswith("Cable Clip.scad")


async def test_cancelling_stops_the_render_and_leaves_nothing(tmp_path):
    import asyncio
    import threading

    class Slow:
        def __init__(self):
            self.started, self.stopped = threading.Event(), threading.Event()

        def __call__(self, argv, timeout):
            self.started.set()
            self.stopped.wait(10)
            return 1, "killed"

        def stop(self):
            self.stopped.set()

    a, _ = _assistant(tmp_path, FakeOpenSCAD(), [f"```openscad\n{CLIP}```"])
    slow = Slow()
    a.cad = Cad(tmp_path / "Jarvis 3D", runner=slow, opener=lambda argv: None,
                finder=lambda _o: (Path("x.com"), Path("x.exe")))
    task = asyncio.ensure_future(_call(a, "model_3d", {"description": "a cable clip"}))
    while not slow.started.is_set():
        await asyncio.sleep(0.01)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert slow.stopped.is_set() and not any((tmp_path / "Jarvis 3D").iterdir())


async def test_edit_a_model_by_name(tmp_path):
    import os

    labelled = CLIP + "// label: CLIP\n"
    a, asked = _assistant(tmp_path, FakeOpenSCAD(), [f"```openscad\n{labelled}```"])
    clip = a.cad.save("Cable Clip", CLIP)
    clip.with_suffix(".stl").write_text(box_stl(40, 12, 10))
    hook = a.cad.save("Hook", "// title: Hook\ncube(5);")
    hook.with_suffix(".stl").write_text(box_stl(5, 5, 5))
    os.utime(clip, (hook.stat().st_mtime - 50,) * 2)  # the hook is newer: the name decides
    res = await _call(a, "model_3d_edit", {"change": "label each part", "model": "the cable clip"})
    assert res.ok and "// title: Cable Clip" in asked[0][1] and "Hook" not in asked[0][1]
    res = await _call(a, "model_3d_edit", {"change": "label it", "model": "spaceship"})
    assert not res.ok and "can't find a model called spaceship" in res.say


async def test_nothing_to_edit_or_no_openscad(tmp_path):
    a, asked = _assistant(tmp_path, FakeOpenSCAD(), [])
    res = await _call(a, "model_3d_edit", {"change": "make it taller"})
    assert not res.ok and "no 3D model to change" in res.say
    a, asked = _assistant(tmp_path, FakeOpenSCAD(), [], found=False)
    res = await _call(a, "model_3d", {"description": "a cube"})
    assert not res.ok and "can't find OpenSCAD" in res.say and asked == []


def test_tools_are_safe_and_phrases_route():
    from jammyvoice.brain.fastpath import match
    from jammyvoice.config.loader import load_config
    from jammyvoice.safety.policy import Policy, SafetyClass

    pol = Policy.from_config(load_config(SHIPPED_CONFIG).safety)
    assert pol.class_of("model_3d") is SafetyClass.SAFE and pol.class_of("model_3d_edit") is SafetyClass.SAFE
    hit = match("Hey Jarvis, make this: a 40 mm cable clip for a 6.5 mm cable", set())
    assert hit.tool == "model_3d" and hit.args == {"description": "make this: a 40 mm cable clip for a 6.5 mm cable"}
    assert match("make me a 3D model of a phone stand", set()).tool == "model_3d"
    assert match("3d print a hook", set()).tool == "model_3d"
    assert match("make it 10 mm taller", set()).tool == "model_3d_edit"
    assert match("make the model wider", set()).tool == "model_3d_edit"
    for other in ("make it louder", "make this window bigger", "make me a cup of tea", "create a folder called 3d prints",
                  "build the project", "change it to 50 percent", "make the volume 40"):
        hit = match(other, set())
        assert hit is None or not hit.tool.startswith("model_3d"), other
    assert match("make a note that the shelf is 30 cm", set()).tool == "take_note"


def test_machina_requests_name_their_part():
    from jammyvoice.brain.fastpath import match

    hit = match('Change my 3D model "Cable Clip (2)": make the hole 6.5 mm', set())
    assert hit.tool == "model_3d_edit" and hit.args == {"change": "make the hole 6.5 mm", "model": "Cable Clip (2)"}
    hit = match("Make a 3D model: a 40 mm cable clip for a 6 mm cable", set())
    assert hit.tool == "model_3d" and "40 mm" in hit.args["description"]


def test_floating_pieces_are_counted_but_a_hollow_is_not(tmp_path):
    from jammyvoice.tools.cad import floating_pieces

    f = tmp_path / "a.stl"
    for body, n in ((_box(0), 0), (_box(0) + _box(5), 1), (_box(0) + _box(5) + _box(9), 2),
                    (_box(0) + _box(5, inside_out=True), 0)):
        f.write_text("solid x\n" + body + "endsolid x\n")
        assert floating_pieces(f) == n
    assert floating_pieces(tmp_path / "missing.stl") == 0


class FloatingOpenSCAD(FakeOpenSCAD):
    """A file that says "float" comes out as a box with another hanging over it."""

    def run(self, argv, timeout):
        self.runs.append(argv)
        code = Path(argv[-1]).read_text()
        if "broken" in code:
            return 1, "ERROR: Parser error in line 3: syntax error"
        Path(argv[argv.index("-o") + 1]).write_text(
            "solid t\n" + _box(0) + (_box(5) if "float" in code else "") + "endsolid t\n")
        return 0, ""


async def test_a_design_with_floating_pieces_is_done_again(tmp_path):
    fake = FloatingOpenSCAD()
    a, asked = _assistant(tmp_path, fake, ["```openscad\n// title: Queen\n// float\ncube(1);\n```",
                                           "```openscad\n// title: Queen\ncube(1);\n```"])
    res = await _call(a, "model_3d", {"description": "a chess queen"})
    assert res.ok and "isn't joined" not in res.say and "float in the air" in asked[1][1]
    assert "float" not in (tmp_path / "Jarvis 3D" / "Queen.scad").read_text()


async def test_the_one_that_did_render_is_kept_and_he_owns_up(tmp_path):
    fake = FloatingOpenSCAD()
    a, _ = _assistant(tmp_path, fake, ["```openscad\n// title: Queen\n// float\ncube(1);\n```"]
                      + ["```openscad\n// title: Queen\n// broken\ncube(1);\n```"] * 2)
    res = await _call(a, "model_3d", {"description": "a chess queen"})
    assert res.ok and "isn't joined on properly" in res.say and len(fake.opened) == 1
    assert "float" in (tmp_path / "Jarvis 3D" / "Queen.scad").read_text()
