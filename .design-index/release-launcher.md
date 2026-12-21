Aliases: release workflow, downloadable exe, go launcher, concept-map-sample.zip, modular js, auto-load maps, drag-and-drop zip

Map:
- go.mod -> Go 1.22 module (`concept-map-studio`, zero external deps)
- web_embed.go -> embedded web UI assets :: webassets.FS
- cmd/studio/main.go -> HTTP server, disk-override resolver, instance reuse, browser launcher :: main, resolveWebFS, handleHealth, probeExistingStudio, listenOrReuse, handleGetData, handleOpenLocal, handleUpload, handleReload, openBrowser
- cmd/studio/picker.go -> native OS folder/zip picker :: pickLocalPath, pickLocalPathWindows, pickLocalPathDarwin, pickLocalPathLinux
- internal/cmap/
  - JSON & wire models -> models.go :: RawConceptCard, CompiledCard, LessonBlock, PrereqTreeGraph, MapBundle, BundlePayload
  - Lesson & tree compiler -> parser.go :: ParseLessonBlocks, ComputeTiersAndUsedBy, BuildPrereqTree, CompileMap
  - Disk/zip/upload loader -> loader.go :: DiscoverAndLoadDir, LoadFolder, LoadZipBytes, LoadUploadedJSONs
  - Unit tests -> cmap_test.go :: TestParseLessonBlocks, TestCompileMapTiersAndHasse, TestLoadZipAndFolder
- web/js/
  - Entry & map loader -> main.js :: applyBundle, init; loader.js :: fetchInitialBundle, openLocalMap, uploadZipFile, uploadFolderFiles, wireMapLoaderControls
  - Split studio modules -> state.js, layout.js (closeTopBarMenus), browser.js, widgets.js, reader.js, tree.js
- .github/workflows/release.yml -> GitHub Actions cross-platform release + sample zip publisher
- run.sh, run.ps1 -> unified dev & release entrypoints (run-web.sh / run-web.ps1 forward to them)
- README.md -> 1-click latest-release download links and dev quick start

Active:
- Ship a minimal-click downloadable Windows executable (`concept-map-studio.exe`) alongside `concept-map-sample.zip` on GitHub Releases via GitHub Actions.
- Use a Go single-binary launcher that embeds `web/` as default, starts a local HTTP server on `127.0.0.1`, and opens the system default browser immediately.
- Support live local overrides: if a `web/` folder exists next to the `.exe`, serve from disk so `index.html`, `style.css`, and JS modules remain directly visible and editable without rebuilding.
- Auto-discover concept-map folders and `.zip` archives located next to the `.exe`, plus open local folders/`.zip` files via the Go server's native OS picker (`POST /api/open-local`, using Windows `IFileOpenDialog` with `FOS_PICKFOLDERS` for a wide Explorer folder dialog) and browser drag-and-drop for both `.zip` archives and regular folders (`webkitGetAsEntry`).
- Top-bar dropdowns and popovers (`View`, `Open Map`, `Font Settings`) are mutually exclusive: opening one closes any other open menu.
- Split monolithic `web/app.js` into native ES modules (`web/js/*.js`) with zero JS bundler.

Tentative:
- Default to stable port `8765` (with `/api/health` instance reuse and fallback `8766..8775` -> `:0`) so browser `localStorage` prefs persist across double-click launches and re-clicking focuses the running instance.
- Expand GitHub Releases to publish Windows `.exe`, macOS `arm64`/`amd64` `.zip` (with `.command` double-click launcher), Linux `amd64` `.tar.gz`, and `concept-map-sample.zip`, linked directly via `releases/latest/download/` in `README.md`.
- Standardize developer launch and release tagging on `./run.sh` (and Windows `.\run.ps1`), keeping `run-web.sh` / `run-web.ps1` as compatibility shims.

Ruled Out:
- Legacy WinForms `FolderBrowserDialog` on Windows — narrow Win95-style tree dialog without address bar or details view [USER]; replaced by `IFileOpenDialog` (`FOS_PICKFOLDERS`); re-open only if COM interop fails on a target Windows build.
- Browser `<input type="file" webkitdirectory>` HTTP upload as the primary folder-open path — triggers browser "Upload X files" prompt and uploads local files over HTTP instead of reading them from disk [USER]; re-open only as a fallback when no local Go server or native picker is available.
- Monolithic single-file `web/app.js` — unmaintainable as features grow [USER]; re-open only if a strict single-file `file://` constraint returns.
- Electron / bundled Chromium — inherited from `web-viewer.md` [USER].
