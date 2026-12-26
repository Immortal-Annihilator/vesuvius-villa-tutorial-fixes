"""Optional offline check with local PHerc0139 and PHerc0814 level-0 Zarr arrays."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

if not __debug__ or not sys.flags.isolated or not sys.flags.dont_write_bytecode or len(sys.argv) != 4:
    raise SystemExit("Use python3 -I -B test_scrolls.py genGetStartedReal.py PHerc0139.zarr/0 PHerc0814.zarr/0")


def offline(event, args):
    if event.startswith("socket."):
        raise PermissionError(event)


sys.addaudithook(offline)
import numpy as np
import tifffile
import zarr

HERE = Path(__file__).resolve().parent
STOCK, FIRST, SECOND = [Path(p).resolve(strict = True) for p in sys.argv[1:]]
assert STOCK.name == "genGetStartedReal.py"
assert sha256(STOCK.read_bytes()).hexdigest() == "53cc6f7558aa18e3c77776d55b4f8c7dbfdeee62dad9e3504b8c361f6992aa67"
# Zero-based native ZYX starts and SHA-256 of C-order uint8 samples, 128 per axis.
CROPS = (
    ((15424, 14400, 17216), "a9da4b061562b02b924bf2b0b4009fb3e2ea7656b82cda43a76d31dc077b58c2"),
    ((12096, 13632, 17984), "0aae3f726cf820f5231c1e86096aac8b564b8c9387342b22cb74682eee89ba03"),
    ((12096, 18240, 13888), "1777e73793a5c136bc3964ffa04fe6387eee66e3d192dac122522f8624b69691"),
    ((12352, 9536, 13120), "1440e4a0a6f69692f013110f9e610b9de75cfc99dd90e72713bc0e33e2ffe6ad"),
    ((14656, 13888, 16960), "e3fa6eec3398446afabdba534e6f3477495091ffe77ebf07b9d74d625bebf73d"),
    ((14912, 13888, 16960), "e0ca1f9b9f9494676c6800d37c32ab56d284a98592bdd9e061335b7048fe6ece"),
)
CHILD = """
import json, os, runpy, sys, tempfile
sys.path[:] = json.loads(sys.argv.pop(1))
sys.argv.pop(0)
assert tempfile.gettempdir() == os.environ["TMPDIR"]
def offline(event, args):
    if event.startswith("socket."):
        raise PermissionError(event)
sys.addaudithook(offline)
runpy.run_path(sys.argv[0], run_name = "__main__")
"""


def prepare(root):
    arrays = [zarr.open_array(str(p), mode = "r") for p in (FIRST, SECOND)]
    for a in arrays:
        assert a.ndim == 3 and a.dtype == np.uint8 and a.chunks == (128, 128, 128)
    v, u = np.indices((96, 96), dtype = np.float32)
    for pad in (0, 64):
        grid = root / f"grid{pad}"
        grid.mkdir()
        for axis, coords in zip("xyz", (u + 16 + pad, u * 0 + 64 + pad, 111 - v)):
            tifffile.imwrite(grid / (axis + ".tif"), coords)
        (grid / "meta.json").write_text('{"scale": 1}')
    for i, (start, digest) in enumerate(CROPS):
        a = arrays[0 if i < 4 else 1]
        cut = np.ascontiguousarray(a[tuple(slice(k, k + 128) for k in start)])
        assert cut.shape == (128,) * 3 and sha256(cut).hexdigest() == digest, ("wrong crop", i, start)
        tifffile.imwrite(root / f"{i}.tif", cut[111:15:-1, 64, 16:112])
        for pad in (0, 64):
            group = zarr.open_group(str(root / f"crop{i}-{pad}.zarr"), mode = "w-")
            block = np.pad(cut, ((0, 0), (pad, pad), (pad, pad)))
            group.create_dataset("0", data = block, chunks = (64,) * 3, compressor = None)
    print("Verified six native crops.", flush = True)


def run(root, fixed):
    def build(label, i, code, pad, full, margin, seed = None):
        out = root / label
        cache = out / "temp"
        cache.mkdir(parents = True)
        if seed:
            for file in (root / seed / "temp").glob("gs_*.npy"):
                shutil.copyfile(file, cache / file.name)
            assert len(list(cache.glob("gs_*.npy"))) == 7
        args = ["seg", "--tifxyz", f"grid{pad}", "--window", "0", "96", "0", "96",
                "--volume", f"crop{i}-{pad}.zarr", "--out", label, "--render-ref", f"{i}.tif",
                "--volume-level", "0", "--render-level", "0", "--slice-level", "0", "--detail-level", "0",
                "--detail-size", "160", "--detail-margin", str(margin), "--margin", "40",
                "--slice-size", "160", "--render-size", "96", "96"]
        if full:
            args.append("--full-slice")
            if code == fixed:
                args.extend(["--cache-revision", "crop1"])
        subprocess.run([sys.executable, "-I", "-B", "-c", CHILD, json.dumps(sys.path), str(code), *args],
                       env = dict(os.environ, TMPDIR = str(cache)), cwd = root,
                       check = True, stdout = subprocess.DEVNULL, timeout = 60)
        target = out / "seg"
        manifest = json.loads((target / "manifest.json").read_bytes())
        for item in manifest["slices"]:
            for axis in (0, 1):
                item["_cropXY"][axis] -= pad
        files = {f.name: sha256(f.read_bytes()).digest() for f in target.glob("*.webp")}
        assert len(files) == (10 if full else 7)
        return manifest, files

    cold = []
    for i in range(6):
        cold.append(build(f"cold{i}", i, STOCK, 64, True, 12))
        assert build(f"first{i}", i, fixed, 64, True, 12) == cold[i]
    stale = 0
    for i in range(6):
        j = (i + 1) % 6
        manifest, actual = build(f"old{j}", j, STOCK, 64, True, 12, f"cold{i}")
        assert manifest == cold[j][0] and actual.keys() == cold[j][1].keys()
        changed = {k for k in actual if actual[k] != cold[j][1][k]}
        assert len(changed) == 9 and "render_o0.webp" not in changed
        assert all(actual[k] == cold[i][1][k] for k in changed)
        stale += len(changed)
        assert build(f"new{j}", j, fixed, 64, True, 12, f"first{i}") == cold[j]
    print(f"PASS. Stale images in stock {stale} / 60, patched 0 / 60.", flush = True)

    different = 0
    for i in range(6):
        for full in (True, False):
            tag = f"edge{i}-{full}"
            ref = build(tag + "-ref", i, STOCK, 64, full, 40)
            base = build(tag + "-base", i, STOCK, 0, full, 40)
            assert ref[0] == base[0] and ref[1].keys() == base[1].keys()
            changed = {k for k in base[1] if base[1][k] != ref[1][k]}
            assert len(changed) == (6 if full else 3) and all(k.startswith(("slice_", "detail_")) for k in changed)
            different += len(changed)
            assert build(tag + "-fix", i, fixed, 0, full, 40) == ref
    print(f"PASS. Border differences in stock {different} / 102, patched 0 / 102. All 12 translated manifests matched.")


with tempfile.TemporaryDirectory(dir = HERE) as tmp:
    root = Path(tmp)
    fixed = root / STOCK.name
    shutil.copyfile(STOCK, fixed)
    subprocess.run(["patch", "-s", "-p3"], cwd = root, input = (HERE / "tutorial.patch").read_bytes(), check = True)
    assert sha256(fixed.read_bytes()).hexdigest() == "1d97b5b84fb4e86ad5bde303484aef5c19b5c6eb272796a47e444750bdd2ff94"
    prepare(root)
    run(root, fixed)
