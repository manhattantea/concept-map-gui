package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"io/fs"
	"net"
	"net/http"
	"os"
	"os/exec"
	"os/signal"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"syscall"
	"time"

	webassets "concept-map-studio"
	"concept-map-studio/internal/cmap"
)

const (
	maxUploadBytes       int64 = 64 << 20 // 64 MiB upload cap
	multipartMemoryBytes int64 = 32 << 20 // 32 MiB multipart form buffer
)

type ServerState struct {
	mu           sync.RWMutex
	mapsDir      string
	diskMaps     []cmap.MapBundle
	uploadedMaps []cmap.MapBundle
	// <~>
	// Tracks local folder and .zip paths opened via the native picker so Reload Local
	// Maps can re-read them directly from disk alongside auto-discovered maps.
	// <~>
	openedPaths []string
}

func main() {
	portFlag := flag.Int("port", 0, "Localhost HTTP port (0 selects an ephemeral port)")
	webDirFlag := flag.String("web-dir", "", "Optional local web/ directory override")
	mapsDirFlag := flag.String("maps-dir", "", "Directory to scan for concept map folders and .zip archives")
	noOpenFlag := flag.Bool("no-open", false, "Do not automatically open the system browser")
	flag.Parse()

	mapsDir := resolveMapsDir(*mapsDirFlag)
	webFS, isDiskWeb, webLabel := resolveWebFS(*webDirFlag, mapsDir)

	state := &ServerState{mapsDir: mapsDir}
	state.reloadDiskMaps()

	mux := http.NewServeMux()
	mux.HandleFunc("/api/data", state.handleGetData)
	mux.HandleFunc("/api/open-local", state.handleOpenLocal)
	mux.HandleFunc("/api/upload", state.handleUpload)
	mux.HandleFunc("/api/reload", state.handleReload)

	fileServer := http.FileServer(http.FS(webFS))
	mux.Handle("/", http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if isDiskWeb {
			w.Header().Set("Cache-Control", "no-store")
		}
		fileServer.ServeHTTP(w, r)
	}))

	addr := fmt.Sprintf("127.0.0.1:%d", *portFlag)
	ln, err := net.Listen("tcp", addr)
	if err != nil {
		fmt.Fprintf(os.Stderr, "Failed to bind %s: %v\n", addr, err)
		os.Exit(1)
	}

	url := fmt.Sprintf("http://%s/", ln.Addr().String())
	payload := state.buildPayload()
	webMode := "embedded"
	if isDiskWeb {
		webMode = fmt.Sprintf("local disk (%s)", webLabel)
	}
	fmt.Printf("Concept Map Studio running at %s\n", url)
	fmt.Printf("  Web assets : %s\n", webMode)
	fmt.Printf("  Maps folder: %s (%d map(s) loaded)\n", mapsDir, len(payload.Maps))
	fmt.Printf("Press Ctrl+C to stop.\n")

	srv := &http.Server{
		Handler:           mux,
		ReadHeaderTimeout: 10 * time.Second,
	}

	go func() {
		if serveErr := srv.Serve(ln); serveErr != nil && !errors.Is(serveErr, http.ErrServerClosed) {
			fmt.Fprintf(os.Stderr, "Server error: %v\n", serveErr)
		}
	}()

	if !*noOpenFlag {
		openBrowser(url)
	}

	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	<-sigCh

	ctx, cancel := context.WithTimeout(context.Background(), 3*time.Second)
	defer cancel()
	_ = srv.Shutdown(ctx)
}

func resolveMapsDir(explicit string) string {
	if strings.TrimSpace(explicit) != "" {
		abs, err := filepath.Abs(explicit)
		if err == nil {
			return abs
		}
		return explicit
	}
	exePath, err := os.Executable()
	if err == nil {
		exeDir := filepath.Dir(exePath)
		tempDir := filepath.Clean(os.TempDir())
		// Fall back to working directory when launched via `go run` from a temp build dir.
		if !strings.HasPrefix(filepath.Clean(exeDir), tempDir) && !strings.Contains(exeDir, "go-build") {
			return exeDir
		}
	}
	cwd, err := os.Getwd()
	if err == nil {
		return cwd
	}
	return "."
}

func hasIndexHTML(dir string) bool {
	info, err := os.Stat(filepath.Join(dir, "index.html"))
	return err == nil && !info.IsDir()
}

func resolveWebFS(explicitWebDir string, mapsDir string) (fs.FS, bool, string) {
	if strings.TrimSpace(explicitWebDir) != "" && hasIndexHTML(explicitWebDir) {
		return os.DirFS(explicitWebDir), true, explicitWebDir
	}
	candidate := filepath.Join(mapsDir, "web")
	if hasIndexHTML(candidate) {
		return os.DirFS(candidate), true, candidate
	}
	sub, err := fs.Sub(webassets.FS, "web")
	if err != nil {
		panic(fmt.Sprintf("embedded web assets missing: %v", err))
	}
	return sub, false, "embedded"
}

func (s *ServerState) buildPayload() cmap.BundlePayload {
	s.mu.RLock()
	defer s.mu.RUnlock()

	uploadedByName := make(map[string]cmap.MapBundle, len(s.uploadedMaps))
	for _, m := range s.uploadedMaps {
		uploadedByName[m.Name] = m
	}

	merged := make([]cmap.MapBundle, 0, len(s.diskMaps)+len(s.uploadedMaps))
	seen := make(map[string]bool, len(s.diskMaps)+len(s.uploadedMaps))
	for _, m := range s.diskMaps {
		if up, ok := uploadedByName[m.Name]; ok {
			merged = append(merged, up)
		} else {
			merged = append(merged, m)
		}
		seen[m.Name] = true
	}
	for _, m := range s.uploadedMaps {
		if !seen[m.Name] {
			merged = append(merged, m)
			seen[m.Name] = true
		}
	}

	return cmap.BundlePayload{
		Version:     1,
		GeneratedAt: time.Now().UTC().Format(time.RFC3339),
		Maps:        merged,
	}
}

func (s *ServerState) reloadDiskMaps() {
	loaded := cmap.DiscoverAndLoadDir(s.mapsDir)

	// <~>
	// Re-loads any local folders or .zip files previously opened via the native picker
	// so manual edits on disk are reflected when the user clicks Reload Local Maps.
	// <~>
	// snapshot s.openedPaths under read lock
	// for each saved path in snapshot
		// call loadLocalPath(path) to re-read from disk
		// if load succeeds and bundle has cards
			// replace existing bundle with matching Name in loaded, or append it

	s.mu.Lock()
	s.diskMaps = loaded
	s.mu.Unlock()
}

// <~>
// Loads a single concept map folder or .zip file directly from a local filesystem
// path without HTTP upload, normalizing if the user picked the inner concepts/ folder.
// <~>
func loadLocalPath(targetPath string) (cmap.MapBundle, error) {
	// stat targetPath; if error return error
	// if targetPath is a directory
		// if basename is "concepts" (case-insensitive) and targetPath directly contains .json files
			// promote targetPath to its parent directory so LoadFolder finds concepts/
		// call cmap.LoadFolder(targetPath)
		// if resulting bundle has 0 cards, return error describing missing concept JSONs
		// return compiled bundle and nil
	// if targetPath ends with ".zip" (case-insensitive)
		// read bytes from disk with os.ReadFile(targetPath)
		// call cmap.LoadZipBytes(filepath.Base(targetPath), data) and return result
	// otherwise return unsupported local file error
}

// <~>
// Handles POST /api/open-local by opening the native OS folder or .zip picker,
// loading the chosen path directly from disk, and registering it for future reloads.
// <~>
func (s *ServerState) handleOpenLocal(w http.ResponseWriter, r *http.Request) {
	// reject non-POST methods with 405 Method Not Allowed
	// decode JSON request body into struct { Kind string } ("folder" or "zip")
	// call pickLocalPath(req.Kind)
	// if err is ErrPickerCanceled
		// return 200 OK with { "canceled": true }
	// if err is ErrPickerUnavailable
		// return 501 Not Implemented with { "error": err.Error(), "fallback": true }
	// if any other picker error
		// return 500 Internal Server Error with error JSON

	// call loadLocalPath(selectedPath)
	// if load fails
		// return 400 Bad Request with error JSON

	// acquire write lock on s.mu
		// append selectedPath to s.openedPaths if not already present (case-normalized on Windows)
		// upsert compiled bundle into s.diskMaps by matching Name
	// release write lock
	// return 200 OK with { "bundle": s.buildPayload(), "selectedMapName": compiled.Name }
}

func writeJSON(w http.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.Header().Set("Cache-Control", "no-store")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(payload)
}

func writeJSONError(w http.ResponseWriter, status int, message string) {
	writeJSON(w, status, map[string]string{"error": message})
}

func (s *ServerState) handleGetData(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		writeJSONError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	writeJSON(w, http.StatusOK, s.buildPayload())
}

func (s *ServerState) handleUpload(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeJSONError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}

	r.Body = http.MaxBytesReader(w, r.Body, maxUploadBytes)
	if err := r.ParseMultipartForm(multipartMemoryBytes); err != nil {
		writeJSONError(w, http.StatusBadRequest, fmt.Sprintf("failed to parse upload: %v", err))
		return
	}
	defer func() {
		if r.MultipartForm != nil {
			_ = r.MultipartForm.RemoveAll()
		}
	}()

	var compiled cmap.MapBundle
	var compileErr error

	if file, header, err := r.FormFile("file"); err == nil {
		defer file.Close()
		data, readErr := io.ReadAll(file)
		if readErr != nil {
			writeJSONError(w, http.StatusBadRequest, fmt.Sprintf("failed to read zip file: %v", readErr))
			return
		}
		compiled, compileErr = cmap.LoadZipBytes(header.Filename, data)
	} else if r.MultipartForm != nil && len(r.MultipartForm.File["files"]) > 0 {
		headers := r.MultipartForm.File["files"]
		fileMap := make(map[string][]byte, len(headers))
		inferredName := strings.TrimSpace(r.FormValue("mapName"))
		for _, fh := range headers {
			f, openErr := fh.Open()
			if openErr != nil {
				continue
			}
			data, readErr := io.ReadAll(f)
			_ = f.Close()
			if readErr != nil {
				continue
			}
			relPath := strings.ReplaceAll(fh.Filename, "\\", "/")
			fileMap[relPath] = data
			if inferredName == "" {
				parts := strings.Split(relPath, "/")
				if len(parts) > 1 && parts[0] != "" {
					inferredName = parts[0]
				}
			}
		}
		if inferredName == "" {
			inferredName = "Uploaded Map"
		}
		compiled, compileErr = cmap.LoadUploadedJSONs(inferredName, fileMap)
	} else {
		writeJSONError(w, http.StatusBadRequest, "no zip or concept JSON files uploaded")
		return
	}

	if compileErr != nil {
		writeJSONError(w, http.StatusBadRequest, compileErr.Error())
		return
	}

	s.mu.Lock()
	replaced := false
	for i := range s.uploadedMaps {
		if s.uploadedMaps[i].Name == compiled.Name {
			s.uploadedMaps[i] = compiled
			replaced = true
			break
		}
	}
	if !replaced {
		s.uploadedMaps = append(s.uploadedMaps, compiled)
	}
	s.mu.Unlock()

	writeJSON(w, http.StatusOK, map[string]any{
		"bundle":          s.buildPayload(),
		"selectedMapName": compiled.Name,
	})
}

func (s *ServerState) handleReload(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeJSONError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	s.reloadDiskMaps()
	writeJSON(w, http.StatusOK, s.buildPayload())
}

func openBrowser(url string) {
	switch runtime.GOOS {
	case "windows":
		_ = exec.Command("rundll32", "url.dll,FileProtocolHandler", url).Start()
	case "darwin":
		_ = exec.Command("open", url).Start()
	default:
		if _, err := exec.LookPath("explorer.exe"); err == nil {
			_ = exec.Command("explorer.exe", url).Start()
		} else if _, err := exec.LookPath("xdg-open"); err == nil {
			_ = exec.Command("xdg-open", url).Start()
		}
	}
}
