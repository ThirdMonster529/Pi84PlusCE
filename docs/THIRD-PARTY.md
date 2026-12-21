# Third-party components
The compiled Pi84 program links runtime portions of the CE C/C++ Toolchain v15.0 and loads the matching CE C libraries. These components are not authored as part of Pi84. The full corresponding upstream toolchain source is available at https://github.com/CE-Programming/toolchain/tree/v15.0; the accompanying source archive may be obtained at https://github.com/CE-Programming/toolchain/archive/refs/tags/v15.0.tar.gz. Pi84's complete corresponding application source and build instructions are included in this archive to allow rebuilding/relinking with modified library versions.

The unmodified CE libraries group is from https://github.com/CE-Programming/libraries/releases/download/v15.0/clibs.8xg, with its separate BSD-2-Clause release repository license and toolchain LGPL notice included alongside the GPL text. Library implementations are in the toolchain source repository.

No source code or assets from novano1d/calcGPT are included. The protocol and UI are original to Pi84. The public CE library interfaces are used according to their documentation.

The compact calculator font contains raster glyphs derived from DejaVu Sans Mono, at 7 pixels. The Bitstream Vera/DejaVu font license and attribution appear in SMALL-FONT-LICENSE.txt.
