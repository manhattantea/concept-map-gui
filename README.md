ConceptMap is a educational tool for generating via LLM a list of concepts for a topic you want to learn about, using the concept-map-skill.

https://github.com/manhattantea/concept-map-skill

![](assets/image-20261217-233439.png)


## Download & Launch

Download the latest build for your platform and launch in one step:

- **Windows**: [concept-map-studio.exe](https://github.com/manhattantea/concept-map-gui/releases/latest/download/concept-map-studio.exe) — double-click to launch.
- **macOS (Apple Silicon)**: [concept-map-studio-macos-arm64.zip](https://github.com/manhattantea/concept-map-gui/releases/latest/download/concept-map-studio-macos-arm64.zip) — unzip and double-click `Launch Concept Map Studio.command`.
- **macOS (Intel)**: [concept-map-studio-macos-amd64.zip](https://github.com/manhattantea/concept-map-gui/releases/latest/download/concept-map-studio-macos-amd64.zip) — unzip and double-click `Launch Concept Map Studio.command`.
- **Linux (x86_64)**: [concept-map-studio-linux-amd64.tar.gz](https://github.com/manhattantea/concept-map-gui/releases/latest/download/concept-map-studio-linux-amd64.tar.gz) — extract and run `./concept-map-studio`.
- **Sample Map (optional)**: [concept-map-sample.zip](https://github.com/manhattantea/concept-map-gui/releases/latest/download/concept-map-sample.zip) — drop into the same folder as the app or drag-and-drop onto the browser window.

## Development

Use `./run.sh` (macOS, Linux, or Git Bash) or `.\run.ps1` (Windows PowerShell):

```bash
./run.sh                    # Start dev server with live web/ assets and open browser
./run.sh live               # Start dev server + Div Inspector bridge on :8766
./run.sh build              # Build local binary into dist/
./run.sh build-all          # Build full cross-platform release matrix into dist/
./run.sh test               # Run Go test suite
./run.sh release v0.1.0     # Run tests, verify clean tree, and create local release tag
```

Windows PowerShell equivalent:

```powershell
.\run.ps1                   # Start dev server with live web/ assets and open browser
.\run.ps1 build             # Build Windows binary into dist\concept-map-studio.exe
.\run.ps1 build-all         # Build full cross-platform release matrix into dist\
.\run.ps1 test              # Run Go test suite
.\run.ps1 release v0.1.0    # Run tests, verify clean tree, and create local release tag
```
