"""Reproduce ordinary tutorial commands on generated arrays, then verify the patch."""
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if not __debug__ or not sys.flags.isolated or not sys.flags.dont_write_bytecode:
    raise SystemExit("Use python3 -I -B with assertions enabled")
if len(sys.argv) != 2:
    raise SystemExit("Supply the stock genGetStartedReal.py")
STOCK = Path(sys.argv[1]).resolve(strict = True)
LIB = json.dumps(sys.path)
def offline(event, args):
    if event.startswith("socket."):
        raise PermissionError(event)


sys.addaudithook(offline)
import numpy as np
import zarr
import tifffile
from PIL import Image, features

# Every process receives its own empty output tree and private TMPDIR.
# Observe .npy reads/writes without replacing any upstream function.
CHILD = r"""
from pathlib import Path
import json, os, runpy, sys, tempfile
sys.path[:] = json.loads(sys.argv.pop(1))
sys.argv.pop(0)
folder = Path(os.environ["TMPDIR"])
assert Path(tempfile.gettempdir()) == folder
accesses = []
def observe(event, args):
    if event.startswith("socket."):
        raise PermissionError(event)
    if event == "open" and isinstance(args[0], str) and args[0].endswith(".npy"):
        file = Path(args[0])
        assert file.parent == folder
        family = file.name.removeprefix("gs_").removeprefix("v5_").split("_")[0]
        accesses.append((family, args[1]))
sys.addaudithook(observe)
runpy.run_path(sys.argv[0], run_name = "__main__")
print(json.dumps(accesses))
"""


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def generate(root):
    # Shared 256 x 768 x 768 native coordinate frame, materialize levels 2 to 4 only.
    z, y, x = np.ogrid[:64, :192, :192]
    value = 1 + (3 * x + 5 * y + 7 * z + 83 * ((x // 8) % 2)) % 239
    support = (48 <= y) & (y < 144) & (48 <= x) & (x < 144)
    v, u = np.indices((24, 32), dtype = np.float32)
    grids = {}
    for grid, delta in (("G", 0), ("H", 32), ("J", -0.25)):
        folder = root / grid
        folder.mkdir()
        grids[grid] = (304 + 4 * u + delta, 368 + 2 * v, 172 - 4 * v)
        for letter, axis in zip("xyz", grids[grid]):
            tifffile.imwrite(folder / f"{letter}.tif", axis.astype(np.float32))
        (folder / "meta.json").write_text('{"scale": 0.25}')
    shapes = {}
    for name, a in (("A", value), ("B", 255 - value)):
        a = np.where(support, a, 0).astype(np.uint8)
        store = zarr.open_group(str(root / (name + ".zarr")), mode = "w-")
        for level in (2, 3, 4):
            step = 2 ** (level - 2)
            data = a[::step, ::step, ::step]
            store.create_dataset(str(level), data = data, chunks = (16, 48, 48), compressor = None)
            shapes[str(level)] = list(data.shape)
        for grid, (xs, ys, zs) in grids.items():
            stack = root / (name + grid)
            stack.mkdir()
            # Synthetic nearby planes plus the corresponding center crop.
            for off in range(-33, 34):
                coords = tuple(np.rint(q / 4).astype(int) for q in (zs, ys + off, xs))
                tifffile.imwrite(stack / f"{off + 33:02}.tif", a[coords])
    return shapes


def execute(root, patched):
    cases = {}
    cached = {}
    products = {}

    def case(name, kind, source = "A", grid = "G", *, seed = (), fixed = False, rev = None):
        folder = root / name
        tmp = folder / "tmp"
        tmp.mkdir(parents = True)
        for prev in seed:
            for file in cached[prev].glob("gs_*.npy"):
                shutil.copyfile(file, tmp / file.name)
        cached[name] = tmp
        sub = "turntable" if kind == "turn" else "seg"
        args = [sub, "--tifxyz", grid, "--window", "0", "32", "0", "24",
                "--volume", source + ".zarr", "--out", name]
        target = folder / "seg"
        if sub == "turntable":
            target.mkdir()
            prev = "plain_A" if grid == "G" else "plain_H"
            shutil.copyfile(root / prev / "seg/manifest.json", target / "manifest.json")
            args += ["--frames", "4", "--cols", "2", "--tile", "64", "64"]
        else:
            args += ["--slice-size", "80", "--render-size", "32", "24"]
            if kind == "plain":
                args += ["--renders", source + grid]
            else:
                args += ["--full-slice", "--detail-size", "80", "--render-ref", source + grid + "/33.tif"]
        if rev:
            args += ["--cache-revision", rev]
        cmd = [sys.executable, "-I", "-B", "-c", CHILD, str(LIB), str(patched if fixed else STOCK), *args]
        run = subprocess.run(cmd, cwd = root, env = dict(os.environ, TMPDIR = str(tmp)),
                             text = True, capture_output = True, timeout = 15)
        if run.returncode:
            raise RuntimeError(f"{name}\n{run.stdout}\n{run.stderr}")
        events = json.loads(run.stdout.splitlines()[-1])
        reads = Counter(f for f, m in events if "r" in m)
        writes = Counter(f for f, m in events if "w" in m)
        artifacts = {p.name: sha(p) for p in sorted(target.iterdir())}
        products[name] = target
        cases[name] = dict(args = args, fixed = fixed, copied_from = list(seed),
                           reads = dict(reads), writes = dict(writes), output_sha256 = artifacts)

    def compare(test, fresh):
        actual = cases[test]["output_sha256"]
        control = cases[fresh]["output_sha256"]
        assert actual.keys() == control.keys()
        changed = {}
        for file in actual:
            if actual[file] == control[file]:
                continue
            if file.endswith(".webp"):
                def rgba(which):
                    with Image.open(products[which] / file) as image:
                        return np.asarray(image.convert("RGBA"))
                a, b = rgba(test), rgba(fresh)
                changed[file] = int(np.count_nonzero(np.any(a != b, axis = 2)))
            else:
                changed[file] = "metadata"
        cases[test]["fresh_control"] = fresh
        cases[test]["unequal_decoded_pixels"] = changed
        return changed

    case("plain_A", "plain")
    case("plain_B", "plain", "B")
    case("plain_H", "plain", grid = "H")
    case("full_A", "full")
    case("full_B", "full", "B")
    case("full_J", "full", grid = "J")
    case("turn_G", "turn")
    case("turn_H", "turn", grid = "H")
    case("plain_after_A", "plain", "B", seed = ("full_A",))
    case("full_after_A", "full", "B", seed = ("full_A",))
    case("detail_after_G", "full", grid = "J", seed = ("full_A",))
    case("turn_after_G", "turn", grid = "H", seed = ("turn_G",))
    assert not compare("plain_after_A", "plain_B")
    assert not cases["plain_after_A"]["reads"] and not cases["plain_after_A"]["writes"]
    for test, fresh, earlier in (
        ("full_after_A", "full_B", "full_A"),
        ("detail_after_G", "full_J", "full_A"),
        ("turn_after_G", "turn_H", "turn_G"),
    ):
        changed = compare(test, fresh)
        cases[test]["equal_to_seed"] = [
            file for file in changed if cases[test]["output_sha256"][file] == cases[earlier]["output_sha256"][file]
        ]

    def fixed(name, kind, fresh, *, seed = (), source = "A", grid = "G", rev = "r1"):
        case(name, kind, source, grid, seed = seed, fixed = True, rev = rev)
        changed = compare(name, fresh)
        assert not changed, (name, changed)
        if rev is None:
            assert not cases[name]["reads"] and not cases[name]["writes"]
        return cases[name]

    slots = {"plane": 3, "detail": 3, "rocrop": 1}
    a = fixed("fixed_A", "full", "full_A", seed = ("full_A",))
    assert a["writes"] == slots and not a["reads"]
    warm = fixed("fixed_warm", "full", "full_A", seed = ("fixed_A",))
    assert warm["reads"] == slots and not warm["writes"]
    target = fixed("fixed_B", "full", "full_B", source = "B", seed = ("fixed_A",))
    assert target["writes"] == slots and not target["reads"]
    delta = fixed("fixed_J", "full", "full_J", grid = "J", seed = ("fixed_A",))
    assert delta["writes"].get("detail") == 3 and delta["reads"].get("plane") == 3
    r2 = fixed("new_revision", "full", "full_A", rev = "r2", seed = ("fixed_A",))
    assert r2["writes"] == slots and not r2["reads"]
    fixed("disabled", "full", "full_B", source = "B", rev = None, seed = ("full_A", "fixed_B"))
    fixed("ordinary", "plain", "plain_B", source = "B", rev = None, seed = ("full_A",))
    g = fixed("fixed_G", "turn", "turn_G", seed = ("turn_G",))
    assert g["writes"] == {"ttpoints": 1} and not g["reads"]
    h = fixed("fixed_H", "turn", "turn_H", grid = "H", seed = ("fixed_G",))
    assert h["writes"] == {"ttpoints": 1} and not h["reads"]
    t = fixed("warm_H", "turn", "turn_H", grid = "H", seed = ("fixed_H",))
    assert t["reads"] == {"ttpoints": 1} and not t["writes"]
    fixed("disabled_H", "turn", "turn_H", grid = "H", rev = None, seed = ("turn_G", "fixed_H"))
    return cases


def check_store_alias(root, patched):
    """Two absolute names resolve alike but Zarr 2 opens different arrays."""
    import runpy
    from types import SimpleNamespace

    code = runpy.run_path(str(patched))
    inner = root / "B" / "inside"
    inner.mkdir(parents = True)
    alias = root / "alias"
    alias.symlink_to(inner, target_is_directory = True)
    for folder, sentinel in ((root, 17), (root / "B", 113)):
        zarr.save(str(folder / "vol.zarr"), np.full((2, 8, 8), sentinel, dtype = np.uint16))
    first = alias / ".." / "vol.zarr"
    second = root / "B" / "vol.zarr"
    assert first.resolve() == second.resolve()
    for path, sentinel in ((first, 17), (second, 113), (first, 17)):
        volume, _ = code["open_volume"](str(path), 0)
        args = SimpleNamespace(volume = str(path), cache_revision = "r1")
        fresh = code["fetch_plane_cached"](volume, 0, 0)
        cached = code["fetch_plane_cached"](volume, 0, 0, cache_args = args)
        assert np.all(fresh == sentinel) and np.array_equal(fresh, cached), (path, cached[0, 0])
    print("PASS. Symlink and parent traversal returned 17, 113 and 17 with one revision.")


def main():
    assert sha(STOCK) == "53cc6f7558aa18e3c77776d55b4f8c7dbfdeee62dad9e3504b8c361f6992aa67"
    with tempfile.TemporaryDirectory(dir = HERE) as directory:
        root = Path(directory)
        os.environ["TMPDIR"] = str(root)
        tempfile.tempdir = str(root)
        patched = root / STOCK.name
        shutil.copyfile(STOCK, patched)
        subprocess.run(["patch", "-s", "-p3"], cwd = root, check = True,
                       input = (HERE / "tutorial.patch").read_bytes())
        assert sha(patched) == "1d97b5b84fb4e86ad5bde303484aef5c19b5c6eb272796a47e444750bdd2ff94"
        check_store_alias(root, patched)
        output = dict(stock_sha256 = sha(STOCK), patched_sha256 = sha(patched),
                      numpy = np.__version__, zarr = zarr.__version__, pillow = Image.__version__,
                      webp = features.version("webp"), tifffile = tifffile.__version__,
                      python = sys.version.split()[0], shapes = generate(root))
        output["runs"] = execute(root, patched)
        tests = output["runs"]
        for name, count in (("full_after_A", 9), ("detail_after_G", 3), ("turn_after_G", 1)):
            changed = tests[name]["unequal_decoded_pixels"]
            assert len(changed) == count and len(tests[name]["equal_to_seed"]) == count
            assert all(isinstance(v, int) and v > 0 for v in changed.values())
        assert len(tests) == 23 and sum(t["fixed"] for t in tests.values()) == 11
        assert all(not t["unequal_decoded_pixels"] for t in tests.values() if t["fixed"])
        print("PASS. Stock reproduces the three stale output cases. All 11 patched controls match fresh output.")


if __name__ == "__main__":
    main()
