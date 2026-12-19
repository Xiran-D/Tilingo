# TGN native backend

`TGNBackend` is a C++ GDExtension that runs the exported TGN ONNX model through
ONNX Runtime CPU. `TGNNet` loads it automatically when `res://ai/tgn.onnx` and
the extension are present; otherwise it falls back to the GDScript forward.

## Runtime files

- `bin/libtgn_native_dyn.windows.template_release.x86_64.dll` — GDExtension (`_dyn` = 动态拓扑版)
- `bin/onnxruntime_tgn.dll` — ONNX Runtime 1.20.1, renamed to avoid the older
  `onnxruntime.dll` that may exist in `C:\Windows\System32`
- `bin/onnxruntime_providers_shared.dll`
- `res://ai/tgn.onnx` — P4b / gen 41, dynamic topology (`n`/`deg_max` inputs, 170 and 360 points)

The import library is generated from the two ORT exports (`OrtGetApiBase`,
`OrtSessionOptionsAppendExecutionProvider_CPU`) with `lib /def:... /name:onnxruntime_tgn.dll`.

## Rebuild

Requires MSVC x64, CMake, Ninja, and a built `godot-cpp` 4.5 tree.

`third_party/onnxruntime/` holds the ONNX Runtime 1.20.1 win-x64 headers and import
libraries. Its two runtime DLLs are byte-identical copies of the ones in `bin/` and are
gitignored; for a local rebuild copy `bin/onnxruntime_tgn.dll` to
`third_party/onnxruntime/runtimes/win-x64/native/onnxruntime.dll` (and likewise for
`onnxruntime_providers_shared.dll`).

```powershell
cmake -S ai/native -B build -G Ninja -DCMAKE_BUILD_TYPE=Release `
  -DGODOT_CPP_ROOT=<godot-cpp> -DGODOT_CPP_BUILD=<godot-cpp-build>
cmake --build build
```

The build must define `TYPED_METHOD_BIND` (already in `CMakeLists.txt`) when
using MSVC, otherwise `godot-cpp` method binding fails.

## Measured

The parity gate (`_tgn_gate.tscn`, lives with the training workspace) with the native backend:

- forward: **2–4 ms** per position (8 threads)
- logits / value / own: max abs error vs PyTorch < 5e-6
- feature build: ~3 ms

GDScript fallback remains available and is selected automatically when the
extension/model is absent; the native backend itself supports dynamic topology
sizes (tested on 170-point `penrose_m` and 360-point `penrose_l`).
