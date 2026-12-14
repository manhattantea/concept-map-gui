package webassets

import "embed"

//go:embed web/index.html web/style.css web/js/*.js
var FS embed.FS
