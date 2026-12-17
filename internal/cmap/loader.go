package cmap

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
)

const maxZipUncompressedBytes int64 = 50 << 20 // 50 MiB safety cap against zip bombs

var ignoredDirs = map[string]bool{
	"web":      true,
	"cmd":      true,
	"internal": true,
	"assets":   true,
	"dist":     true,
}

func hasConceptJSONs(dir string) bool {
	conceptsDir := filepath.Join(dir, "concepts")
	entries, err := os.ReadDir(conceptsDir)
	if err != nil {
		return false
	}
	for _, e := range entries {
		if !e.IsDir() && strings.HasSuffix(strings.ToLower(e.Name()), ".json") {
			return true
		}
	}
	return false
}

func DiscoverAndLoadDir(rootDir string) []MapBundle {
	bundles := make([]MapBundle, 0)

	if hasConceptJSONs(rootDir) {
		bundles = append(bundles, LoadFolder(rootDir))
	}

	entries, err := os.ReadDir(rootDir)
	if err != nil {
		return bundles
	}

	sort.Slice(entries, func(i, j int) bool {
		return entries[i].Name() < entries[j].Name()
	})

	for _, entry := range entries {
		name := entry.Name()
		if strings.HasPrefix(name, ".") || ignoredDirs[name] {
			continue
		}
		fullPath := filepath.Join(rootDir, name)
		if entry.IsDir() {
			if hasConceptJSONs(fullPath) {
				bundles = append(bundles, LoadFolder(fullPath))
			}
			continue
		}
		if strings.HasSuffix(strings.ToLower(name), ".zip") {
			data, readErr := os.ReadFile(fullPath)
			if readErr != nil {
				continue
			}
			bundle, zipErr := LoadZipBytes(name, data)
			if zipErr == nil && len(bundle.Cards) > 0 {
				bundles = append(bundles, bundle)
			}
		}
	}

	return bundles
}

func LoadFolder(mapDir string) MapBundle {
	conceptsDir := filepath.Join(mapDir, "concepts")
	entries, err := os.ReadDir(conceptsDir)
	if err != nil {
		return CompileMap(filepath.Base(mapDir), mapDir, "folder", nil, fmt.Sprintf("failed to read concepts directory: %v", err))
	}

	var jsonFiles []string
	for _, entry := range entries {
		if !entry.IsDir() && strings.HasSuffix(strings.ToLower(entry.Name()), ".json") {
			jsonFiles = append(jsonFiles, entry.Name())
		}
	}
	sort.Strings(jsonFiles)

	rawCards := make([]RawConceptCard, 0, len(jsonFiles))
	var warnings []string
	for _, fname := range jsonFiles {
		fullPath := filepath.Join(conceptsDir, fname)
		data, readErr := os.ReadFile(fullPath)
		if readErr != nil {
			warnings = append(warnings, fmt.Sprintf("%s: %v", fname, readErr))
			continue
		}
		var card RawConceptCard
		if unmarshalErr := json.Unmarshal(data, &card); unmarshalErr != nil {
			warnings = append(warnings, fmt.Sprintf("%s: %v", fname, unmarshalErr))
			continue
		}
		card.FilePath = fullPath
		rawCards = append(rawCards, card)
	}

	return CompileMap(filepath.Base(mapDir), mapDir, "folder", rawCards, strings.Join(warnings, "; "))
}

func isConceptZipPath(name string) (bool, string) {
	cleaned := path.Clean(strings.ReplaceAll(name, "\\", "/"))
	if strings.HasPrefix(cleaned, "__MACOSX/") || strings.Contains(cleaned, "/__MACOSX/") {
		return false, ""
	}
	if !strings.HasSuffix(strings.ToLower(cleaned), ".json") {
		return false, ""
	}
	parts := strings.Split(cleaned, "/")
	for i, seg := range parts {
		if seg == "concepts" && i == len(parts)-2 {
			if i == 1 && parts[0] != "" && parts[0] != "." {
				return true, parts[0]
			}
			if i == 0 {
				return true, ""
			}
		}
	}
	return false, ""
}

func LoadZipBytes(archiveName string, data []byte) (MapBundle, error) {
	zr, err := zip.NewReader(bytes.NewReader(data), int64(len(data)))
	if err != nil {
		return MapBundle{}, fmt.Errorf("invalid zip archive: %w", err)
	}

	type zipCandidate struct {
		file *zip.File
		root string
	}
	candidates := make([]zipCandidate, 0)
	inferredRoot := ""
	for _, zf := range zr.File {
		if zf.FileInfo().IsDir() {
			continue
		}
		ok, root := isConceptZipPath(zf.Name)
		if !ok {
			continue
		}
		candidates = append(candidates, zipCandidate{file: zf, root: root})
		if inferredRoot == "" && root != "" {
			inferredRoot = root
		}
	}

	sort.Slice(candidates, func(i, j int) bool {
		return candidates[i].file.Name < candidates[j].file.Name
	})

	mapName := inferredRoot
	if mapName == "" {
		base := filepath.Base(archiveName)
		mapName = strings.TrimSuffix(base, filepath.Ext(base))
		if mapName == "" {
			mapName = "Uploaded Map"
		}
	}

	var totalRead int64
	rawCards := make([]RawConceptCard, 0, len(candidates))
	var warnings []string

	for _, cand := range candidates {
		zf := cand.file
		rc, openErr := zf.Open()
		if openErr != nil {
			warnings = append(warnings, fmt.Sprintf("%s: %v", zf.Name, openErr))
			continue
		}
		remaining := maxZipUncompressedBytes - totalRead
		if remaining <= 0 {
			_ = rc.Close()
			return MapBundle{}, errors.New("zip archive exceeds 50 MiB uncompressed limit")
		}
		limited := io.LimitReader(rc, remaining+1)
		content, readErr := io.ReadAll(limited)
		_ = rc.Close()
		if readErr != nil {
			warnings = append(warnings, fmt.Sprintf("%s: %v", zf.Name, readErr))
			continue
		}
		totalRead += int64(len(content))
		if totalRead > maxZipUncompressedBytes {
			return MapBundle{}, errors.New("zip archive exceeds 50 MiB uncompressed limit")
		}

		var card RawConceptCard
		if unmarshalErr := json.Unmarshal(content, &card); unmarshalErr != nil {
			warnings = append(warnings, fmt.Sprintf("%s: %v", zf.Name, unmarshalErr))
			continue
		}
		rawCards = append(rawCards, card)
	}

	if len(rawCards) == 0 {
		return MapBundle{}, errors.New("no concepts/*.json found in zip (expected concepts/*.json or <map-name>/concepts/*.json)")
	}

	return CompileMap(mapName, archiveName, "zip", rawCards, strings.Join(warnings, "; ")), nil
}

func LoadUploadedJSONs(mapName string, files map[string][]byte) (MapBundle, error) {
	if strings.TrimSpace(mapName) == "" {
		mapName = "Uploaded Map"
	}

	names := make([]string, 0, len(files))
	hasConceptsDir := false
	for name := range files {
		norm := strings.ReplaceAll(name, "\\", "/")
		if !strings.HasSuffix(strings.ToLower(norm), ".json") {
			continue
		}
		if strings.Contains(norm, "/concepts/") || strings.HasPrefix(norm, "concepts/") {
			hasConceptsDir = true
		}
		names = append(names, name)
	}
	sort.Strings(names)

	rawCards := make([]RawConceptCard, 0, len(names))
	var warnings []string
	for _, name := range names {
		norm := strings.ReplaceAll(name, "\\", "/")
		if hasConceptsDir && !strings.Contains(norm, "/concepts/") && !strings.HasPrefix(norm, "concepts/") {
			continue
		}
		var card RawConceptCard
		if err := json.Unmarshal(files[name], &card); err != nil {
			warnings = append(warnings, fmt.Sprintf("%s: %v", name, err))
			continue
		}
		if strings.TrimSpace(card.ID) == "" {
			continue
		}
		rawCards = append(rawCards, card)
	}

	if len(rawCards) == 0 {
		return MapBundle{}, errors.New("no valid concept JSON cards found in uploaded files")
	}

	return CompileMap(mapName, mapName, "upload", rawCards, strings.Join(warnings, "; ")), nil
}
