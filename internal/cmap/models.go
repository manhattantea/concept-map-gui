// <~>
// Defines the raw concept card JSON input schema and the compiled JSON wire format
// served by /api/data to the browser UI. Keeps field names identical to web/build.py
// so all existing lesson widgets, tree graphs, and file browser filters work unchanged.
// <~>
package cmap

type RawConceptCard struct {
	ID            string         `json:"id"`
	Title         string         `json:"title"`
	Domain        string         `json:"domain"`
	Description   string         `json:"description"`
	Role          string         `json:"role"`
	DepthTier     string         `json:"depth_tier"`
	Status        string         `json:"status"`
	Foundational  bool           `json:"foundational"`
	InScope       *bool          `json:"in_scope,omitempty"`
	Tags          []string       `json:"tags"`
	Prerequisites []string       `json:"prerequisites"`
	ComposedOf    []string       `json:"composed_of"`
	Related       []string       `json:"related"`
	Lesson        string         `json:"lesson"`
	Widgets       map[string]any `json:"widgets"`
}

type LessonBlock struct {
	Type     string         `json:"type"`
	Level    int            `json:"level,omitempty"`
	Text     string         `json:"text,omitempty"`
	Markdown string         `json:"markdown,omitempty"`
	Kind     string         `json:"kind,omitempty"`
	Title    string         `json:"title,omitempty"`
	Language string         `json:"language,omitempty"`
	Code     string         `json:"code,omitempty"`
	Latex    string         `json:"latex,omitempty"`
	WidgetID string         `json:"widget_id,omitempty"`
	SourceID string         `json:"source_id,omitempty"`
	Spec     map[string]any `json:"spec,omitempty"`
	Blocks   []LessonBlock  `json:"blocks,omitempty"`
}

type CompiledCard struct {
	ID            string         `json:"id"`
	Title         string         `json:"title"`
	Domain        string         `json:"domain"`
	Description   string         `json:"description"`
	Role          string         `json:"role"`
	DepthTier     string         `json:"depth_tier"`
	Status        string         `json:"status"`
	Foundational  bool           `json:"foundational"`
	IsExternal    bool           `json:"is_external"`
	Tier          int            `json:"tier"`
	Tags          []string       `json:"tags"`
	Prerequisites []string       `json:"prerequisites"`
	ComposedOf    []string       `json:"composed_of"`
	Related       []string       `json:"related"`
	UsedBy        []string       `json:"used_by"`
	Widgets       map[string]any `json:"widgets"`
	Blocks        []LessonBlock  `json:"blocks"`
}

type TreeNode struct {
	Layer       int      `json:"layer"`
	X           float64  `json:"x"`
	Y           float64  `json:"y"`
	Width       float64  `json:"width"`
	Height      float64  `json:"height"`
	IsLeafBasic bool     `json:"is_leaf_basic"`
	ParentIDs   []string `json:"parent_ids"`
	ChildIDs    []string `json:"child_ids"`
}

type PrereqTreeGraph struct {
	RootID     string              `json:"root_id"`
	MaxLayer   int                 `json:"max_layer"`
	Layers     [][]string          `json:"layers"`
	Nodes      map[string]TreeNode `json:"nodes"`
	Edges      [][2]string         `json:"edges"`
	CycleEdges [][2]string         `json:"cycle_edges"`
}

type MapBundle struct {
	Name          string                     `json:"name"`
	Path          string                     `json:"path"`
	Source        string                     `json:"source,omitempty"`
	Error         string                     `json:"error,omitempty"`
	DefaultRootID *string                    `json:"default_root_id"`
	Cards         map[string]*CompiledCard   `json:"cards"`
	Trees         map[string]PrereqTreeGraph `json:"trees"`
}

type BundlePayload struct {
	Version     int         `json:"version"`
	GeneratedAt string      `json:"generated_at"`
	Maps        []MapBundle `json:"maps"`
}
