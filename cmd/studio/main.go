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
	defaultPort          int   = 8765
	fallbackPortSpan     int   = 10
	healthCheckTimeout         = 300 * time.Millisecond
	maxUploadBytes       int64 = 64 << 20 // 64 MiB upload cap
	multipartMemoryBytes int64 = 32 << 20 // 32 MiB multipart form buffer
)

type ServerState struct {
	mu           sync.RWMutex
	mapsDir      string
	diskMaps     []cmap.MapBundle
	uploadedMaps []cmap.MapBundle
	openedPaths  []string
}

func main() {
	portFlag := flag.Int("port", defaultPort, "Localhost HTTP port (0 selects an ephemeral port)")
	webDirFlag := flag.String("web-dir", "", "Optional local web/ directory override")
	mapsDirFlag := flag.String("maps-dir", "", "Directory to scan for concept map folders and .zip archives")
	noOpenFlag := flag.Bool("no-open", false, "Do not automatically open the system browser")
	flag.Parse()

	portExplicit := false
	flag.Visit(func(f *flag.Flag) {
		if f.Name == "port" {
			portExplicit = true
		}
	})

	ln, existingURL, err := listenOrReuse(*portFlag, portExplicit)
	if existingURL != "" {
		fmt.Printf("Concept Map Studio is already running at %s\n", existingURL)
		if !*noOpenFlag {
			openBrowser(existingURL)
		}
		return
	}
	if err != nil {
		fmt.Fprintf(os.Stderr, "Failed to start server: %v\n", err)
		os.Exit(1)
	}

	mapsDir := resolveMapsDir(*mapsDirFlag)
	webFS, isDiskWeb, webLabel := resolveWebFS(*webDirFlag, mapsDir)

	state := &ServerState{mapsDir: mapsDir}
	state.reloadDiskMaps()

	mux := http.NewServeMux()
	mux.HandleFunc("/api/health", handleHealth)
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

	s.mu.RLock()
	opened := append([]string(nil), s.openedPaths...)
	s.mu.RUnlock()

	for _, p := range opened {
		bundle, err := loadLocalPath(p)
		if err != nil || len(bundle.Cards) == 0 {
			continue
		}
		replaced := false
		for i := range loaded {
			if loaded[i].Name == bundle.Name {
				loaded[i] = bundle
				replaced = true
				break
			}
		}
		if !replaced {
			loaded = append(loaded, bundle)
		}
	}

	s.mu.Lock()
	s.diskMaps = loaded
	s.mu.Unlock()
}

func loadLocalPath(targetPath string) (cmap.MapBundle, error) {
	info, err := os.Stat(targetPath)
	if err != nil {
		return cmap.MapBundle{}, err
	}

	if info.IsDir() {
		loadDir := targetPath
		if strings.EqualFold(filepath.Base(targetPath), "concepts") {
			if entries, readErr := os.ReadDir(targetPath); readErr == nil {
				for _, entry := range entries {
					if !entry.IsDir() && strings.HasSuffix(strings.ToLower(entry.Name()), ".json") {
						loadDir = filepath.Dir(targetPath)
						break
					}
				}
			}
		}
		bundle := cmap.LoadFolder(loadDir)
		if len(bundle.Cards) == 0 {
			return cmap.MapBundle{}, fmt.Errorf("no concept JSON files found in %s", targetPath)
		}
		return bundle, nil
	}

	if strings.HasSuffix(strings.ToLower(targetPath), ".zip") {
		data, readErr := os.ReadFile(targetPath)
		if readErr != nil {
			return cmap.MapBundle{}, readErr
		}
		return cmap.LoadZipBytes(filepath.Base(targetPath), data)
	}

	return cmap.MapBundle{}, fmt.Errorf("unsupported local file: %s", targetPath)
}

func (s *ServerState) handleOpenLocal(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeJSONError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}

	var req struct {
		Kind string `json:"kind"`
	}
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
		writeJSONError(w, http.StatusBadRequest, fmt.Sprintf("invalid request body: %v", err))
		return
	}

	selectedPath, err := pickLocalPath(req.Kind)
	if errors.Is(err, ErrPickerCanceled) {
		writeJSON(w, http.StatusOK, map[string]any{"canceled": true})
		return
	}
	if errors.Is(err, ErrPickerUnavailable) {
		writeJSON(w, http.StatusNotImplemented, map[string]any{
			"error":    err.Error(),
			"fallback": true,
		})
		return
	}
	if err != nil {
		writeJSONError(w, http.StatusInternalServerError, err.Error())
		return
	}

	compiled, loadErr := loadLocalPath(selectedPath)
	if loadErr != nil {
		writeJSONError(w, http.StatusBadRequest, loadErr.Error())
		return
	}

	s.mu.Lock()
	alreadyTracked := false
	for _, existing := range s.openedPaths {
		if (runtime.GOOS == "windows" && strings.EqualFold(existing, selectedPath)) || existing == selectedPath {
			alreadyTracked = true
			break
		}
	}
	if !alreadyTracked {
		s.openedPaths = append(s.openedPaths, selectedPath)
	}

	replaced := false
	for i := range s.diskMaps {
		if s.diskMaps[i].Name == compiled.Name {
			s.diskMaps[i] = compiled
			replaced = true
			break
		}
	}
	if !replaced {
		s.diskMaps = append(s.diskMaps, compiled)
	}
	s.mu.Unlock()

	writeJSON(w, http.StatusOK, map[string]any{
		"bundle":          s.buildPayload(),
		"selectedMapName": compiled.Name,
	})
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

func handleHealth(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		writeJSONError(w, http.StatusMethodNotAllowed, "method not allowed")
		return
	}
	writeJSON(w, http.StatusOK, map[string]string{"app": "concept-map-studio"})
}

func probeExistingStudio(port int) (string, bool) {
	healthURL := fmt.Sprintf("http://127.0.0.1:%d/api/health", port)
	client := &http.Client{Timeout: healthCheckTimeout}
	resp, err := client.Get(healthURL)
	if err != nil {
		return "", false
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		return "", false
	}

	var payload struct {
		App string `json:"app"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&payload); err != nil {
		return "", false
	}
	if payload.App == "concept-map-studio" {
		return fmt.Sprintf("http://127.0.0.1:%d/", port), true
	}
	return "", false
}

func listenOrReuse(preferredPort int, explicit bool) (net.Listener, string, error) {
	if explicit {
		ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", preferredPort))
		return ln, "", err
	}

	if ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", preferredPort)); err == nil {
		return ln, "", nil
	}

	if existingURL, ok := probeExistingStudio(preferredPort); ok {
		return nil, existingURL, nil
	}

	for offset := 1; offset <= fallbackPortSpan; offset++ {
		if ln, err := net.Listen("tcp", fmt.Sprintf("127.0.0.1:%d", preferredPort+offset)); err == nil {
			return ln, "", nil
		}
	}

	ln, err := net.Listen("tcp", "127.0.0.1:0")
	return ln, "", err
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
