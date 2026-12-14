package cmap

import (
	"archive/zip"
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestParseLessonBlocks(t *testing.T) {
	lesson := `# Intro

Paragraph text with **bold**.

::widget[demo_stepper]

` + "```python" + `
print("hi")
` + "```" + `

$$x^2 + y^2 = z^2$$

> [!TIP] Quick Hint
> Remember the invariant.

> [!SOLUTION] Worked Answer
> First step.
>
> ` + "```" + `
> x = 1
> ` + "```" + `
`
	blocks := ParseLessonBlocks(lesson)
	if len(blocks) != 7 {
		t.Fatalf("expected 7 blocks, got %d: %+v", len(blocks), blocks)
	}
	if blocks[0].Type != "heading" || blocks[0].Level != 1 || blocks[0].Text != "Intro" {
		t.Errorf("unexpected heading block: %+v", blocks[0])
	}
	if blocks[1].Type != "markdown" {
		t.Errorf("unexpected markdown block: %+v", blocks[1])
	}
	if blocks[2].Type != "widget_ref" || blocks[2].WidgetID != "demo_stepper" {
		t.Errorf("unexpected widget_ref block: %+v", blocks[2])
	}
	if blocks[3].Type != "code" || blocks[3].Language != "python" || blocks[3].Code != `print("hi")` {
		t.Errorf("unexpected code block: %+v", blocks[3])
	}
	if blocks[4].Type != "math" || blocks[4].Latex != `x^2 + y^2 = z^2` {
		t.Errorf("unexpected math block: %+v", blocks[4])
	}
	if blocks[5].Type != "callout" || blocks[5].Kind != "tip" || blocks[5].Title != "Quick Hint" {
		t.Errorf("unexpected callout block: %+v", blocks[5])
	}
	if blocks[6].Type != "solution_drawer" || blocks[6].Title != "Worked Answer" || len(blocks[6].Blocks) != 2 {
		t.Errorf("unexpected solution_drawer block: %+v", blocks[6])
	}
}

func TestCompileMapTiersAndHasse(t *testing.T) {
	raw := []RawConceptCard{
		{ID: "root", Title: "Root", Status: "generated", Prerequisites: []string{"mid", "base"}},
		{ID: "mid", Title: "Mid", Status: "generated", Prerequisites: []string{"base", "ext-topic"}},
		{ID: "base", Title: "Base", Status: "generated"},
	}
	bundle := CompileMap("test-map", "test-map", "folder", raw, "")
	if len(bundle.Cards) != 4 {
		t.Fatalf("expected 4 cards including external stub, got %d", len(bundle.Cards))
	}
	if !bundle.Cards["ext-topic"].IsExternal || bundle.Cards["ext-topic"].Status != "external_stub" {
		t.Errorf("expected ext-topic external stub, got %+v", bundle.Cards["ext-topic"])
	}
	if bundle.Cards["base"].Tier != 0 || bundle.Cards["mid"].Tier != 1 || bundle.Cards["root"].Tier != 2 {
		t.Errorf("unexpected tiers: base=%d mid=%d root=%d",
			bundle.Cards["base"].Tier, bundle.Cards["mid"].Tier, bundle.Cards["root"].Tier)
	}
	if bundle.DefaultRootID == nil || *bundle.DefaultRootID != "root" {
		t.Errorf("expected default root 'root', got %v", bundle.DefaultRootID)
	}

	tree := bundle.Trees["root"]
	// Hasse reduction must drop the transitive root->base edge since root->mid->base exists.
	for _, e := range tree.Edges {
		if e[0] == "root" && e[1] == "base" {
			t.Errorf("expected transitive edge root->base to be reduced by Hasse, edges=%v", tree.Edges)
		}
	}
	if tree.MaxLayer != 2 {
		t.Errorf("expected max_layer 2, got %d", tree.MaxLayer)
	}
}

func TestLoadZipAndFolder(t *testing.T) {
	tmp := t.TempDir()
	conceptsDir := filepath.Join(tmp, "sample-map", "concepts")
	if err := os.MkdirAll(conceptsDir, 0o755); err != nil {
		t.Fatal(err)
	}
	cardJSON, _ := json.Marshal(RawConceptCard{
		ID:     "index",
		Title:  "Index",
		Status: "generated",
		Lesson: "## Overview\n\nHello.",
	})
	if err := os.WriteFile(filepath.Join(conceptsDir, "index.json"), cardJSON, 0o644); err != nil {
		t.Fatal(err)
	}

	discovered := DiscoverAndLoadDir(tmp)
	if len(discovered) != 1 || discovered[0].Name != "sample-map" || len(discovered[0].Cards) != 1 {
		t.Fatalf("unexpected discovered bundles: %+v", discovered)
	}

	var buf bytes.Buffer
	zw := zip.NewWriter(&buf)
	w, err := zw.Create("zipped-map/concepts/index.json")
	if err != nil {
		t.Fatal(err)
	}
	if _, err := w.Write(cardJSON); err != nil {
		t.Fatal(err)
	}
	if err := zw.Close(); err != nil {
		t.Fatal(err)
	}

	zipBundle, err := LoadZipBytes("sample.zip", buf.Bytes())
	if err != nil {
		t.Fatalf("LoadZipBytes failed: %v", err)
	}
	if zipBundle.Name != "zipped-map" || len(zipBundle.Cards) != 1 {
		t.Fatalf("unexpected zip bundle: %+v", zipBundle)
	}

	uploaded, err := LoadUploadedJSONs("my-folder", map[string][]byte{
		"my-folder/concepts/index.json": cardJSON,
	})
	if err != nil {
		t.Fatalf("LoadUploadedJSONs failed: %v", err)
	}
	if uploaded.Name != "my-folder" || len(uploaded.Cards) != 1 {
		t.Fatalf("unexpected uploaded bundle: %+v", uploaded)
	}
}
