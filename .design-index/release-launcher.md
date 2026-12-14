Aliases: release workflow, downloadable exe, go launcher, concept-map-sample.zip, modular js, auto-load maps, drag-and-drop zip

Map:
- go.mod -> Go 1.22 module (`concept-map-studio`, zero external deps)
- web_embed.go -> embedded web UI assets :: webassets.FS
- cmd/studio/main.go -> HTTP server, disk-override resolver, browser launcher :: main, resolveWebFS, handleGetData, handleUpload, handleReload, openBrowser
- internal/cmap/
  - JSON & wire models -> models.go :: RawConceptCard, CompiledCard, LessonBlock, PrereqTreeGraph, MapBundle, BundlePayload
  - Lesson & tree compiler -> parser.go :: ParseLessonBlocks, ComputeTiersAndUsedBy, BuildPrereqTree, CompileMap
  - Disk/zip/upload loader -> loader.go :: DiscoverAndLoadDir, LoadFolder, LoadZipBytes, LoadUploadedJSONs
  - Unit tests -> cmap_test.go :: TestParseLessonBlocks, TestCompileMapTiersAndHasse, TestLoadZipAndFolder
- web/js/
  - Entry & map loader -> main.js :: applyBundle, init; loader.js :: fetchInitialBundle, uploadZipFile, uploadFolderFiles, wireMapLoaderControls
  - Split studio modules -> state.js, layout.js, browser.js, widgets.js, reader.js, tree.js
- .github/workflows/release.yml -> GitHub Actions Windows .exe + sample zip publisher

Active:
- Ship a minimal-click downloadable Windows executable (`concept-map-studio.exe`) alongside `concept-map-sample.zip` on GitHub Releases via GitHub Actions.
- Use a Go single-binary launcher that embeds `web/` as default, starts a local HTTP server on `127.0.0.1`, and opens the system default browser immediately.
- Support live local overrides: if a `web/` folder exists next to the `.exe`, serve from disk so `index.html`, `style.css`, and JS modules remain directly visible and editable without rebuilding.
- Auto-discover concept-map folders and `.zip` archives located next to the `.exe`, plus support in-UI drag-and-drop and an Open Folder/Zip button.
- Split monolithic `web/app.js` into native ES modules (`web/js/*.js`) with zero JS bundler.

Ruled Out:
- Monolithic single-file `web/app.js` — unmaintainable as features grow [USER]; re-open only if a strict single-file `file://` constraint returns.
- Electron / bundled Chromium — inherited from `web-viewer.md` [USER].
