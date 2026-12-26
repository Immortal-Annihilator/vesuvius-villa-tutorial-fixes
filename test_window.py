"""Local half-open XY window tests against a physically padded stock CLI oracle."""
import hashlib
import json
import os
from pathlib import Path
import runpy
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
from PIL import Image, features
import tifffile
import zarr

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

# name, support [x0, x1) [y0, y1), unscaled surface x0 and y, U count, grid scale
CASES = (
    ("low", (5, 92, 5, 91), 8.75, 48, 80, 8),
    ("high", (39, 126, 40, 126), 42.75, 82, 80, 8),
    ("both", (0, 128, 0, 128), 16.75, 64, 96, 1),
    ("interior", (32, 96, 34, 95), 40.75, 64, 48, 8),
)
PAD = 32


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def direct_test(patched):
    read = runpy.run_path(str(patched))["read_xy"]
    planes = np.arange(2 * 7 * 11, dtype = np.uint16).reshape(2, 7, 11) + 1
    count = 0
    bounds = ((-20, -9), (-4, 2), (-1, 21), (0, 1), (2, 6), (6, 11), (8, 15), (16, 23))
    for y0, y1 in bounds:
        for x0, x1 in bounds:
            expected = np.array([
                [planes[1, y, x] if 0 <= y < 7 and 0 <= x < 11 else 0 for x in range(x0, x1)]
                for y in range(y0, y1)
            ], dtype = planes.dtype)
            for original, zi in ((planes[1], None), (planes, 1)):
                actual = read(original, y0, y1, x0, x1, zi = zi)
                assert actual.dtype == expected.dtype and np.array_equal(actual, expected)
                count += 1
    return count


def fixtures(root, case):
    _, (left, right, top, bottom), first, y, width, scale = case
    zz, yy, xx = np.ogrid[:32, :128, :128]
    value = 1 + (7 * xx + 13 * yy + 11 * zz + 93 * ((xx // 4) % 2)) % 253
    support = (left <= xx) & (xx < right) & (top <= yy) & (yy < bottom)
    small = np.where(support, value, 0).astype(np.uint8)
    v, u = np.indices((24, width), dtype = np.float32)
    grids = (first + u, np.full_like(u, y), 28 - v)
    reference = small[tuple(np.rint(q).astype(int) for q in reversed(grids))]
    tifffile.imwrite(root / "ref.tif", reference)
    for name, shift in (("native", 0), ("oracle", PAD)):
        folder = root / name
        folder.mkdir()
        (folder / "meta.json").write_text(json.dumps({"scale": 1 / scale}))
        for label, grid in zip("xyz", grids):
            offset = 0 if label == "z" else shift
            tifffile.imwrite(folder / f"{label}.tif", scale * (grid + offset))
        # Build larger physical arrays, without calling read_xy or np.pad.
        side = 128 + 2 * shift
        padded = np.zeros((32, side, side), np.uint8)
        padded[:, shift:shift + 128, shift:shift + 128] = small
        volume = zarr.open_group(str(folder / "vol.zarr"), mode = "w-")
        if scale == 8:
            volume.create_dataset("3", data = padded, chunks = (16, 64, 64), compressor = None)
            detailed = padded.repeat(2, axis = 0).repeat(2, axis = 1).repeat(2, axis = 2)
            volume.create_dataset("2", data = detailed, chunks = (16, 64, 64), compressor = None)
        else:
            assert scale == 1
            volume.create_dataset("0", data = padded, chunks = (16, 64, 64), compressor = None)


def invoke(root, patched, case, mode, version):
    name, _, _, _, width, scale = case
    script = patched if version == "patched" else STOCK
    folder = "oracle" if version == "oracle" else "native"
    work = root / f"{mode}-{version}"
    tmp = work / "tmp"
    tmp.mkdir(parents = True)
    args = ["seg", "--volume", f"{folder}/vol.zarr", "--tifxyz", folder,
            "--window", "0", str(width), "0", "24", "--render-ref", "ref.tif",
            "--render-size", str(width), "24", "--slice-size", "96", "--detail-size", "80",
            "--margin", str(28 * scale), "--detail-margin", str(28 * scale),
            "--out", work.name]
    if mode == "full":
        args += ["--full-slice"]
    if scale == 1:
        for level in ("volume", "slice", "detail", "render"):
            args += [f"--{level}-level", "0"]
    cmd = [sys.executable, "-I", "-B", "-c", CHILD, str(LIB), str(script), *args]
    proc = subprocess.run(cmd, cwd = root, env = dict(os.environ, TMPDIR = str(tmp)),
                          text = True, capture_output = True, timeout = 20)
    if proc.returncode:
        raise RuntimeError(f"{name} {mode} {version}\n{proc.stdout}\n{proc.stderr}")
    output = work / "seg"
    hashes = {f.name: sha(f) for f in sorted(output.iterdir())}
    assert len(hashes) == (11 if mode == "full" else 8)
    return dict(args = args, hashes = hashes,
                detail_array_shapes = sorted([list(np.load(p, allow_pickle = False).shape)
                                              for p in tmp.glob("gs_detail_*.npy")]))


def compare(root, case, mode, result):
    name, _, _, _, _, scale = case
    by_version = {key: value["hashes"] for key, value in result.items()}
    old, new, oracle = (by_version[k] for k in ("stock", "patched", "oracle"))
    assert old.keys() == new.keys() == oracle.keys()
    assert old["manifest.json"] == new["manifest.json"]

    def manifest(version):
        return json.loads((root / f"{mode}-{version}/seg/manifest.json").read_text())

    actual = manifest("patched")
    translated = manifest("oracle")
    for item in translated["slices"]:
        x, y, side = item["_cropXY"]
        item["_cropXY"] = [round(x - PAD * scale, 1), round(y - PAD * scale, 1), side]
    assert actual == translated, (name, mode, "translated manifest differs")
    changed = {}
    unchanged = []
    for file in new:
        if file.endswith(".webp"):
            assert new[file] == oracle[file], (name, mode, file, "oracle mismatch")
        if new[file] == old[file]:
            unchanged.append(file)
            continue
        assert file.startswith(("slice_", "detail_")), file

        def pixels(version):
            with Image.open(root / f"{mode}-{version}/seg" / file) as image:
                return np.asarray(image.convert("RGBA"))

        a, b = pixels("stock"), pixels("patched")
        changed[file] = int(np.count_nonzero(np.any(a != b, axis = 2)))
    if name == "interior":
        assert not changed
    return dict(versions = result, changed_pixels = changed, unchanged = unchanged,
                translated_manifest_equal = True, images_equal_oracle = len(new) - 1,
                crop_xy = actual["slices"][0]["_cropXY"])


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
        report = dict(stock_sha256 = sha(STOCK), patched_sha256 = sha(patched),
                      numpy = np.__version__, zarr = zarr.__version__, webp = features.version("webp"),
                      pillow = Image.__version__, python = sys.version.split()[0], tifffile = tifffile.__version__,
                      direct_rectangles = direct_test(patched), cases = {})
        for case in CASES:
            with tempfile.TemporaryDirectory(dir = root) as data:
                inputs = Path(data)
                fixtures(inputs, case)
                for mode in ("full", "plain"):
                    key = f"{case[0]}_{mode}"
                    results = {kind: invoke(inputs, patched, case, mode, kind)
                               for kind in ("stock", "oracle", "patched")}
                    report["cases"][key] = compare(inputs, case, mode, results)
                    print(key, report["cases"][key]["changed_pixels"], file = sys.stderr)
        assert len(report["cases"]) == 8
        assert sum(len(t["changed_pixels"]) for t in report["cases"].values()) == 27
        assert sum(t["images_equal_oracle"] for t in report["cases"].values()) == 68
        print("PASS. 68 images and eight translated manifests matched the bordered reference.")


if __name__ == "__main__":
    main()
