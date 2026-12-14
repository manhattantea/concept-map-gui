// <~>
// Builds the self-contained HTML/CSS/JS shell rendered inside OpenIDEA's
// sandboxed Body::Html sidepanel. Hosts an isolated preview stage with a
// top breadcrumb/mode bar, a nested srcdoc iframe for CSS containment, a
// visual highlight box + dimmed backdrop mask, and an Isolate mode canvas.
// <~>

// <~>
// Returns the complete HTML document string for the right-docked sidepanel.
// Communicates with DivInspectorPlugin exclusively through openidea.postMessage
// and openidea.onMessage (no external scripts or network calls).
// <~>
pub fn build_shell_html() -> String {
    // return static HTML document containing:
    //   1. <style> for inspector chrome (dark/neutral IDE palette using system-ui & monospace fonts):
    //      - full-viewport flex column (100vw x 100vh, overflow hidden)
    //      - top header bar pinned to top (36px height, 1px bottom border, 0 10px padding):
    //        - left: scrollable 1-line breadcrumb trail (e.g. "section#app › div.card › div.title") with active chip accented
    //        - right: box-model size pill ("320 × 48 px") and segmented mode toggle ("Highlight" | "Isolate")
    //      - stage container filling remaining height (position: relative, flex: 1, subtle checkerboard background in Isolate mode)
    //      - nested <iframe id="stage-frame" sandbox="allow-same-origin"> filling 100% width and height of stage
    //      - empty-state centered card showing "Open an HTML or JSX file and move the caret onto an element."
    //
    //   2. <script> handling bidirectional messaging with Rust via openidea.onMessage / openidea.postMessage:
    //      - on openidea.onMessage(raw):
    //        - parse JSON PreviewSnapshot
    //        - if snapshot.supported is false: show empty state card, hide stage-frame, clear size pill, return
    //        - update breadcrumb bar and Highlight/Isolate toggle active state
    //        - write full document into stage-frame.srcdoc containing:
    //          - reset + snapshot.inlineCss
    //          - injected inspector overlay CSS:
    //            - [data-oi-active="true"] gets 2px solid #38bdf8 outline, rgba(56, 189, 248, 0.14) tint, and ::after tag badge
    //            - in Highlight mode: 4-rect dimmed backdrop overlay (rgba(15, 23, 42, 0.55)) masking everything outside the active element's bounding rect
    //            - in Isolate mode: non-ancestor elements get visibility: hidden / opacity: 0.06 (or active subtree cloned into centered isolation wrapper with padding/margin guides) so only the edited element stands out cleanly
    //          - snapshot.annotatedHtml inside <body>
    //        - on stage-frame load:
    //          - query [data-oi-id="<snapshot.activeId>"] inside stage-frame.contentDocument
    //          - if found:
    //            - mark data-oi-active="true" and scrollIntoView({ block: "nearest", inline: "nearest" })
    //            - measure getBoundingClientRect() and update header size pill ("<w> × <h> px") and 4-rect backdrop mask coordinates
    //            - attach resize/scroll listener inside stage-frame to keep backdrop mask aligned with the active element
    //          - attach delegated click listener on stage-frame.contentDocument:
    //            - find closest [data-oi-id] target, preventDefault(), read data-oi-line and data-oi-col
    //            - call openidea.postMessage(JSON.stringify({ type: "select-element", line, col }))
    //
    //      - on Highlight / Isolate button click:
    //        - call openidea.postMessage(JSON.stringify({ type: "set-isolate", enabled }))
    //
    //      - on DOMContentLoaded:
    //        - call openidea.postMessage(JSON.stringify({ type: "ready" })) so the plugin pushes the current editor snapshot immediately
}
