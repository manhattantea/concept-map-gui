# Div Inspector (OpenIDEA Plugin Prototype)

Highlights and isolates the HTML or JSX element under your editor caret inside an OpenIDEA right-hand sidepanel.

## Quickstart (from `openidea.sh/en/plugins/quickstart`)

1. Install the OpenIDEA plugin CLI:
   ```bash
   cargo install --locked --git https://github.com/l0ng-ai/openidea ide-host --bin openidea-plugin
   ```
2. Run unit tests against the SDK mock host:
   ```bash
   cd openidea-div-inspector && cargo test
   ```
3. Build and validate the WebAssembly component (`dist/plugin.wasm`):
   ```bash
   openidea-plugin build
   ```
4. Link the folder into OpenIDEA for live development:
   ```bash
   openidea-plugin link
   ```
5. In OpenIDEA: open **Settings › Plugins**, select **Div Inspector** under *Linked for development*, click **Review Permissions… → Allow**, then open the **Div Inspector** tool window on the right stripe (or run **Div Inspector: Open Div Inspector** via Find Action).
