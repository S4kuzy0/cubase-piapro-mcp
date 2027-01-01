# Cubase MCP and Piapro MCP

[简体中文](README.md) · **English**

This repository contains two local MCP services that you can register separately. **Cubase** handles projects, MIDI, and mixing. **Piapro** handles vocal scores and the Piapro Studio editor. You can run both in one Python environment to bring a vocal track into a Cubase project.

| Task | Service to register | Source and version |
| --- | --- | --- |
| Read and write standard MIDI files, inspect CPR files, control transport and mixing, or export a mixdown | `cubase` | [Cubase MCP 0.7.0](cubase-mcp/README.md) |
| Edit VSQX or legacy binary PPSF files and inspect singers and note expressions | `piapro` | [Piapro MCP 0.6.1](src/piapro_mcp/server.py) |
| Open a Piapro instance from a Cubase track, import a score, and export vocals | Both | [Cubase track tools](cubase-mcp/src/cubase_mcp/server.py) · [Piapro host integration](src/piapro_mcp/host.py) |

## Install and connect

Use Windows x64 Python 3.12 for the standard binary-dependency setup. The locked [python-rtmidi 1.5.8 distributions](https://pypi.org/project/python-rtmidi/1.5.8/#files) include a CPython 3.12 Windows x64 wheel but no CPython 3.13/3.14 Windows x64 wheel (checked 2027-01-02). Newer Python versions may require a separately built native wheel or compiler; no-dependency package smoke does not validate that route. Both packages still declare Python >=3.12. These PowerShell commands target the `codex/piapro-split` branch and explicitly require a binary wheel for python-rtmidi to avoid accidental source compilation. If you already have it checked out, start at `py -3.12 -m venv` in the repository root.

```powershell
git clone --branch codex/piapro-split https://github.com/S4kuzy0/cubase-piapro-mcp.git
Set-Location cubase-piapro-mcp
py -3.12 -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --only-binary=python-rtmidi .\cubase-mcp .
```

The [Piapro package](pyproject.toml) at the repository root uses the [Cubase package](cubase-mcp/pyproject.toml) for file verification, locks, and host integration. Install both packages even if you only register Piapro. For Cubase alone, replace the last line with `& $python -m pip install --only-binary=python-rtmidi .\cubase-mcp`.

In the same PowerShell window, run one or both of the commands below. Other MCP clients can start each stdio service with the same absolute Python path and module arguments.

```powershell
codex mcp add piapro -- $python -I -B -X utf8 -m piapro_mcp.server
codex mcp add cubase -- $python -I -B -X utf8 -m cubase_mcp.server
```

Reconnect the client and call `get_capabilities` on each registered service. Piapro should report `vsqx3`, `vsqx4`, and legacy PPSF support. Cubase should report `standard-midi`. You can check this before opening a project.

## Inspect a score first

Give the Piapro service the full path to a local score. Here is a sample request for your client.

> Use piapro's inspect_project to read my VSQX file. Enable include_notes and return the first 10 notes. List their IDs and the SHA-256 of the source file. Leave the original unchanged.

- **Edit or transpose notes.** Pass the hash you just read as `expected_sha256` to `edit_notes` or `transpose_notes` and choose a new output path. Inspect the output again before making further edits. Note IDs belong to the file version you inspected.
- **Adjust the vocal performance.** For VSQX, use `set_vsqx_singer` and `set_control_curve`. For legacy PPSF, check singers, vibrato, and EVEC with `piapro_list_singers` and `piapro_read_note_expression` before editing. EVEC support is limited to validated Hatsune Miku data.
- **Check the file format.** The service supports legacy binary PPSF. Piapro Studio NT projects in ZIP format are currently unsupported.

## Connect both editors on Windows

1. Install Cubase, Piapro Studio, and the voicebanks you need locally. Follow the [Cubase setup instructions](cubase-mcp/README.md) to install the MIDI Remote driver and create the `CP MCP To Cubase` and `CP MCP From Cubase` loopMIDI ports. Both services share this setup. If you set `CUBASE_PIAPRO_STATE_DIR`, point both services to the same directory so they share recovery records and operation locks.
2. On the Cubase service, call `daw_get_status` to verify feedback, then `cubase_list_tracks`. On the Piapro service, pass the latest track list `revision` to `cubase_load_piapro`. Use only one Piapro plug-in instance at a time across all hosts on the computer. Adding the first instance through the selector fallback requires explicit permission and has only been validated on the English Cubase 14 layout.
3. Stop the transport and use `piapro_import` to import the inspected score. The tool saves a recovery copy and checks the imported data by reading it back. When changing a singer or note expression in the editor, use the revision from the corresponding Piapro query. A Cubase track revision cannot substitute for either one. Native file operations require confirmed stopped playback and recording through the MIDI Remote feedback; disconnected or incomplete feedback is rejected, and transport is checked again just before the native command.
4. Export to a new path with `piapro_export`. VSQX and PPSF preserve the score. WAV exports the currently selected track in Piapro. To export a mix of the entire project, use `cubase_export_project_wav` on the Cubase service. Save the Cubase project separately after making changes.

## Locate each service in the source tree

Both packages have a `run_server.py` and a `tests/` directory. The launcher at the repository root starts only Piapro. For Cubase project or transport issues, begin with the launcher in the subdirectory.

| Service | Launcher and package manifest | Implementation and tests |
| --- | --- | --- |
| Piapro | [run_server.py](run_server.py) · [pyproject.toml](pyproject.toml) | [Scores and editor](src/piapro_mcp/) · [Tests](tests/) · [Service split and verification notes](docs/project-memory.md) |
| Cubase | [run_server.py](cubase-mcp/run_server.py) · [pyproject.toml](cubase-mcp/pyproject.toml) | [Projects and host](cubase-mcp/src/cubase_mcp/) · [Tests](cubase-mcp/tests/) · [Driver and template scripts](cubase-mcp/scripts/) |

To check both services, install both local packages as described above. From the repository root, use the same virtual environment to install the [test dependencies](requirements.lock) and run each suite separately.

```powershell
.\.venv\Scripts\python.exe -m pip install --only-binary=python-rtmidi -r requirements.lock
.\.venv\Scripts\python.exe -m pytest -q tests
.\.venv\Scripts\python.exe -m pytest -q cubase-mcp/tests
```

Piapro's [communication tests](tests/test_mcp.py) use the bundled blank score to check stdio calls. Some vocal tests need local PPSF samples and skip when the corresponding samples are unavailable. The Cubase [driver test](cubase-mcp/tests/test_driver_contract.py) requires Node.js. Automated tests cover only a subset of real host configurations.

## Migrate from earlier versions

Existing `cubase-piapro` clients can keep using an installed copy of 0.5.6. New clients can register the two module names shown above. The original combined implementation remains on [codex/midi-track-authoring](https://github.com/S4kuzy0/cubase-piapro-mcp/tree/codex/midi-track-authoring). The examples, installation instructions, and CI on [main](https://github.com/S4kuzy0/cubase-piapro-mcp/tree/main) apply to that branch. See the [project notes](docs/project-memory.md) for the history of the split and the scope of live testing.

## License

Original code is licensed under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). Piapro uses LibreSVIP's binary model and UtaFormatix's VSQX template. Cubase uses parser components from CubaseTools. See the [Piapro notices](THIRD_PARTY_NOTICES.md) and [Cubase notices](cubase-mcp/THIRD_PARTY_NOTICES.md) for sources and licenses. The repository does not include host software, commercial plug-ins, or voicebanks.

## Offline maintenance smoke gate

Run `python -B tests/run_offline_smoke.py` from the checkout (or use its absolute path from another working directory). Python 3.12+ only; no dependency installation, DAW, live MIDI, music/media or user-library access. The suite uses the bundled Cubase source snapshot and checks mocked dispatch boundaries; unknown/disconnected transport is rejected, including a state change immediately before dispatch.

The smoke uses explicit process-local MCP exception and empty MIDI shims; it is not a server/runtime or real DAW compatibility test. The single `.github/workflows/offline-smoke.yml` workflow runs the same command on Linux and Windows with read-only repository permissions. A nonzero status (including failed discovery or incorrect source imports) fails CI. The full project test suite still requires the dependencies specified in `pyproject.toml` and appropriate hardware/manual setup; this gate is deliberately separate and makes no live-operation claims.

The offline smoke also validates direct runtime imports against declared package dependencies, not just
the development lock file. A wheel produced and installed with `--no-deps` is only a package integrity
check; the real MCP launch and desktop tools require their declared runtime dependencies.

For an already-built local wheel, run the reusable artifact check:

    python -B tests/check_wheel_install.py path/to/piapro_mcp.whl --cubase-wheel path/to/cubase_mcp.whl

Use the declared Python 3.12+ and an existing pip. The verifier checks ZIP/RECORD integrity and
the dependency metadata, installs only the supplied wheel pair into a fresh temporary target with
`--no-deps --no-index`, then validates the installed source and pure-function/console-entrypoint
metadata. The actual MCP server, DAW, device and audio operations remain untested here.
