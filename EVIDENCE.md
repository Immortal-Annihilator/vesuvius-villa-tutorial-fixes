# Evidence for the tutorial image corrections

26 December 2026 · [Setup and test commands](README.md)

All comparisons used the same [original Villa script](https://github.com/ScrollPrize/villa/blob/c8f498097390750cf514c4029281f332ed863a15/scrollprize.org/scripts/genGetStartedReal.py) and the combined patch in this package. The earlier cache experiment used a cache-only change. The full local replay repeated it with the packaged correction and matched its recorded outputs. These are selected stress tests. Several images share the same slice, transform or source. The counts measure output files and give no estimate of production frequency.

## 1. Changing the source with the same geometry

Six native 128³ crops used a flat, generated 96 × 96 tifxyz grid so every source requested identical array indices. Each crop supplied its own zero-offset TIFF. The other offsets were sampled from that crop's volume. The test switched 0 → 1 → 2 → 3 → 4 → 5 → 0, including two changes of manuscript. Each new build received only the preceding source's cache from the same implementation. Patched builds used the same revision string on distinct paths.

A stale file had to differ from a fresh original build for the requested source and match the preceding source byte for byte. The original CLI kept all six current center images and all six manifests. Each switch nevertheless carried over three slices, three insets and three nonzero offset renders.

| Comparison | Original | Patched |
|---|---:|---:|
| Stale WebPs with `seg --full-slice --render-ref` | 54 / 60 | 0 / 60 |
| Stale WebPs after excluding all padded full slices | 36 / 42 | 0 / 42 |
| Decoded pixels differing after that exclusion | 621,568 / 681,984 | 0 / 681,984 |

The last row counts display pixels, including effects of normalization and encoding. The ordinary pre-rendered stack path without full slices already bypasses these caches. Turntable selection and symlink cases were tested separately on generated arrays.

## 2. Crossing an XY boundary with a fresh cache

With the border removed, a full-slice request for [−24, 151) on each axis of a 128 × 128 plane could select its last 24 × 24 pixels and stretch them to fill the output. The reference added a 64-pixel zero border on every side of the original input and shifted the mesh by the same amount. This moves the complete requested frame inside the enlarged array. Each build started with an empty cache.

| WebPs different from reference | Original | Patched |
|---|---:|---:|
| Full slices, insets and renders | 36 / 60 | 0 / 60 |
| Ordinary slices and renders | 18 / 42 | 0 / 42 |
| Total on six crops | 54 / 102 | 0 / 102 |

All 12 patched manifests agreed after undoing the XY translation. Each branch includes the same 24 unchanged render controls. For an ordinary Y origin of −23.5, the first array index is −24. The manifest retains its fractional coordinate. This test establishes agreement with the translated reference at the existing precision.

### How to repeat the two comparisons

[test_scrolls.py](test_scrolls.py) reads local copies of the following public masked volumes. Each row gives the start of a 128³ cube as zero-based **Z, Y, X** at level 0. The script checks the SHA-256 of every C-order uint8 crop. With native 128³ chunks, each start requires two chunks per axis, beginning at the integer quotient of each coordinate by 128.

| Index | Specimen | Scan | Volume | Start |
|---|---|---|---|---|
| 0 | [PHerc0139](https://scrollprize.org/data_browser/PHerc0139) | 20251205005141 | 20260102150214 | 15424, 14400, 17216 |
| 1 | PHerc0139 | 20251205005141 | 20260102150214 | 12096, 13632, 17984 |
| 2 | PHerc0139 | 20251205005141 | 20260102150214 | 12096, 18240, 13888 |
| 3 | PHerc0139 | 20251205005141 | 20260102150214 | 12352, 9536, 13120 |
| 4 | [PHerc0814](https://scrollprize.org/data_browser/PHerc0814) | 20251206184543 | 20260309142202 | 14656, 13888, 16960 |
| 5 | PHerc0814 | 20251206184543 | 20260309142202 | 14912, 13888, 16960 |

The optional 60-build replay checks the 60 cache images, 102 boundary images and translated manifests. It does not need figure files. Decoded pixel totals, same-source warm reads and the following mesh study were checked separately.

## 3. Already studied PHerc0211 mesh window

The [PHerc0211 catalogue](https://scrollprize.org/data_browser/PHerc0211) identifies scan `20250720140115` and volume `20250821151803`. The v9 segment `20261028201525-crop1711-lines123-v9` supplied mesh rows [38, 54) and columns [136, 160). The local input used 36 archived blocks at native Z planes 8594, 8513 and 8433, Y [3840, 4224) and X [2944, 3456). Each comparison used the same 28-layer render stack. A 128-pixel XY border and translated mesh supplied the original-script reference.

A full-slice request for 559 × 559 pixels stretched an 88 × 24 corner. Original outputs differed on 6 / 9 full-path and 3 / 6 ordinary-path images. All 15 corrected files matched. This is a separate reported result requiring the chart and its source inputs. It is outside the bundled six-crop test.

**Remaining limitation.** On this chart, increasing Z maps down the image. Only 24 / 72 measured intersections fell in the generator's assigned feedback bands. The patch leaves that association unchanged. The comparison validates image placement only. It establishes no general physical registration, sheet identity, reading gain or live website behavior.

## Provenance and scope

The real-data replays used archived local samples. Independent automated checks reconstructed the reference images and examined the original block hashes. The generated suites ran on macOS. An earlier Linux attempt with the cache-only change ended before assertions. No cross-platform or remote performance claim follows.

The three linked Vesuvius Challenge catalogue entries identify the scans as CC BY-NC 4.0. Consult the [project's data and citation guidance](https://scrollprize.org/data). No scan data, chart arrays, figures or model outputs accompany the MIT code.
