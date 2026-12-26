# Correct CT images in the Villa tutorial generator

The same projected trace can appear over a different volume or a magnified corner of a slice. This patch fixes both failures in [Villa's tutorial generator](https://github.com/ScrollPrize/villa/blob/c8f498097390750cf514c4029281f332ed863a15/scrollprize.org/scripts/genGetStartedReal.py). It changes one script and preserves WebP and manifest formats. There are no new runtime dependencies.

| Measured problem | Original | Patched |
|---|---:|---:|
| Stale images after six source switches | 54 / 60 | 0 / 60 |
| Images differing from the translated border control on six crops | 54 / 102 | 0 / 102 |
| Images differing on a PHerc0211 mesh window | 9 / 15 | 0 / 15 |

[Evidence and exact controls](EVIDENCE.md) explain the deliberately selected cases, repeated outputs and remaining limits. The patch corrects the image shown to someone inspecting a surface. It supplies no new ink detection or reading.

## Run the regression tests

Use a disposable copy of [Villa at c8f498097390750cf514c4029281f332ed863a15](https://github.com/ScrollPrize/villa/tree/c8f498097390750cf514c4029281f332ed863a15). Only the unmodified script at its original relative path is needed. Set `VILLA` to the absolute root of that copy. Start in the extracted patch directory with a writable filesystem, Python 3.12, Git, `patch`, `shasum` and support for directory symlinks. Review the source before running it.

```sh
set -eu
shasum -a 256 -c SHA256SUMS
script="$VILLA/scrollprize.org/scripts/genGetStartedReal.py"
printf '%s  %s\n' 53cc6f7558aa18e3c77776d55b4f8c7dbfdeee62dad9e3504b8c361f6992aa67 "$script" | shasum -a 256 -c -
git -C "$VILLA" apply --check "$PWD/tutorial.patch"
```

The following environment targets local input only. These versions were tested on macOS with WebP support. Use an existing compatible environment or install them into a new one.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python3 -m pip install numpy==1.26.4 Pillow==10.4.0 zarr==2.18.7 numcodecs==0.15.1 tifffile==2023.4.12
python3 -I -B test_cache.py "$script"
python3 -I -B test_window.py "$script"
```

Both tests work on temporary copies. They use generated arrays and block Python socket events. The cache suite runs 23 CLI builds and checks separate stores whose paths resolve alike. The window suite runs 24 builds and checks 128 direct reads. Expect all 11 corrected cache controls, 68 window images and eight translated manifests to match. The differences printed for the original edge cases are intentional.

**Optional real-data test.** Before applying the patch, point `PHERC0139` and `PHERC0814` at existing local masked Zarr roots for the exact volumes in [EVIDENCE.md](EVIDENCE.md). Only the level-zero metadata and 48 specified native chunks are needed. The test reads the input in place, checks all six crop digests and creates disposable local fixtures. It makes no downloads. Allow several hundred MB of scratch space.

```sh
python3 -I -B test_scrolls.py "$script" "$PHERC0139/0" "$PHERC0814/0"
```

## Apply and use

Apply once to the pristine script. Regenerate into a fresh output directory. Previously exported images remain unchanged.

```sh
git -C "$VILLA" apply "$PWD/tutorial.patch"
printf '%s  %s\n' 1d97b5b84fb4e86ad5bde303484aef5c19b5c6eb272796a47e444750bdd2ff94 "$script" | shasum -a 256 -c -
```

For example, use the following with a local level-zero Zarr group, a co-registered 96 × 96 tifxyz grid and its 96 × 96 offset-zero reference TIFF. Adapt the window and dimensions to your inputs. The example uses small local crops because `--full-slice` reads entire planes.

```sh
python3 -I -B "$script" seg --tifxyz grid --window 0 96 0 96 \
  --volume crop.zarr --volume-level 0 --full-slice --slice-level 0 \
  --render-ref center.tif --render-level 0 --render-size 96 96 \
  --detail-level 0 --detail-size 160 --detail-margin 12 \
  --slice-size 160 --out fresh-output
```

### Cache behavior

Persistent reuse defaults to off. This can increase reads. For an immutable version, add `--cache-revision r1` to `seg` or `turntable` and use a private, trusted `TMPDIR` with a single writer. Change the revision whenever the data or target behind a path changes. Leave it unset if that guarantee is unavailable.

The new cache namespace separates sources, revisions, levels and selections, including ordered turntable indices. A local key includes the literal argument, working directory for relative paths and resolved path. Zarr can collapse `..` before following symlinks, so resolution alone can merge distinct sources. Entries require intact files. Remote stores need Villa's normal remote dependencies and were outside these tests.

### Border behavior

Ordinary slices, full slices and insets keep the requested XY frame. Negative fractional bounds round down. The script reads only the valid intersection and fills its exterior with raw zeros before tone mapping and resizing. Exterior pixels carry no CT evidence and can appear gray on signed inputs. Check Z bounds, nonempty support, reference alignment and requested sizes separately. Very large requested frames still need memory for padding.

## Provenance

AI agents implemented, tested and independently reviewed this standalone patch. No human review, upstream endorsement or production adoption is claimed. The code is offered under the [MIT license](LICENSE) with the [original Villa notice](https://github.com/ScrollPrize/villa/blob/c8f498097390750cf514c4029281f332ed863a15/LICENSE). The source data retain their separate terms. No scans, derived images, models or credentials are bundled.
