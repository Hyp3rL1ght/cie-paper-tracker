# Windows runtime third-party notices

This folder describes a qualification payload for CIE Paper Tracker. See
`../build-manifest.json` for exact inputs, versions and checksums.

- The official embeddable CPython distribution carries its license and bundled
  third-party terms in `../runtime/LICENSE.txt`. The Microsoft VC runtime files
  originate in that official ZIP. Confirm the applicable Microsoft redistribution
  terms before public distribution.
- Vendored Python wheels retain their complete `*.dist-info` metadata and
  license files in `../runtime/packages`.
- `frontend.md` lists Vite's JavaScript module notices. The
  `frontend-supplements/` directory includes Tailwind's CSS license, the
  Apache 2.0 text for MathJax's Apache-licensed font packages and available
  notices from the npm tree for components embedded in pdfmake. The frontend
  also ships its DejaVu notices in `../app/dist/licenses`.
- Xpdf 4.06 is an unmodified separate command-line executable from Glyph & Cog,
  run through its file-based interface. `xpdf/` has the vendor documentation,
  both GPL texts and the matching upstream source archive, including CMake
  build files. Xpdf is offered under GPL version 2 or version 3. These terms
  govern Xpdf. The source archive is provided alongside the executable at no
  additional charge.

A public release still requires project distribution authorization and a
review of the exact payload's upstream terms and corresponding-source
completeness. In particular, the MathJax font npm packages omit font-specific
notice files, and the pdfmake browser bundle contains prebuilt dependencies
that Vite cannot enumerate. Verify complete font attribution and the exact
embedded versions and their notices before external distribution.
