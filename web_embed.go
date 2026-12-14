// <~>
// Embeds the static web UI assets (HTML, CSS, and ES modules) into the Go binary
// so end users can run a single executable with zero loose files. Imported by
// cmd/studio/main.go as the fallback whenever no local web/ folder exists next to the exe.
// <~>
package webassets

import "embed"

//go:embed web/index.html web/style.css web/js/*.js
var FS embed.FS
