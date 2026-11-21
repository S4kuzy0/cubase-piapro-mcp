# Third-party notices

## LibreSVIP binary PPSF model

Source: https://github.com/SoulMelody/LibreSVIP

Pinned commit: `98d2e5cd84eb139bb611b8c9159d996962c5d1c9`.

`libresvip/plugins/ppsf/legacy_model.py` is vendored as `_vendor/libresvip_legacy/model.py`. MIT license and copyright notice are included beside it. Two local schema corrections are applied after native Piapro A/B verification: active EVEC stores a length-prefixed voicebank name rather than a byte flag; vibrato breakpoints store a 16-bit value followed by a 32-bit position. Original upstream hashes remain in the provenance manifest. Only the binary schema is reused; the general lossy Project conversion pipeline and the upstream MCP server are not included.

## UtaFormatix VSQX template

Source: https://github.com/sdercolin/utaformatix3/blob/master/core/src/main/resources/format_templates/template.vsqx

Template blob: `1af31cbe468dabd1b6f8872654835fa9a66955df`.

Copyright 2020 sdercolin. Apache License, Version 2.0. The template and license are included under `assets/`. New scores replace the template voice table with a user-supplied local voice table and generate new note data. No user song or voicebank is distributed.

## Runtime dependencies

The official MCP Python SDK, lxml, mido, python-rtmidi, construct and construct-typing are installed as dependencies, with their upstream licenses. Versions are fixed in the tested dependency snapshot. No code from the alternative AGPL yoka server is included.
