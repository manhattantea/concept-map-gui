package cmap

import (
	"math"
	"regexp"
	"sort"
	"strings"
)

var (
	widgetRefRe = regexp.MustCompile(`^\s*::widget\[([^\]]+)\]\s*$`)
	calloutRe   = regexp.MustCompile(`^\s*>\s*\[!([A-Za-z0-9_-]+)\]\s*(.*)$`)
	headingRe   = regexp.MustCompile(`^(#{1,6})\s+(.+?)\s*$`)
)

func ParseLessonBlocks(lesson string) []LessonBlock {
	normalized := strings.ReplaceAll(lesson, "\r\n", "\n")
	normalized = strings.ReplaceAll(normalized, "\r", "\n")
	if strings.TrimSpace(normalized) == "" {
		return []LessonBlock{}
	}

	blocks := make([]LessonBlock, 0)
	var mdBuf []string

	flushMarkdown := func() {
		if len(mdBuf) == 0 {
			return
		}
		text := strings.TrimSpace(strings.Join(mdBuf, "\n"))
		mdBuf = mdBuf[:0]
		if text != "" {
			blocks = append(blocks, LessonBlock{
				Type:     "markdown",
				Markdown: text,
			})
		}
	}

	lines := strings.Split(normalized, "\n")
	for i := 0; i < len(lines); i++ {
		line := lines[i]
		trimmed := strings.TrimSpace(line)

		if m := widgetRefRe.FindStringSubmatch(line); m != nil {
			flushMarkdown()
			widgetID := strings.TrimSpace(m[1])
			if widgetID != "" {
				blocks = append(blocks, LessonBlock{
					Type:     "widget_ref",
					WidgetID: widgetID,
				})
			}
			continue
		}

		if strings.HasPrefix(trimmed, "```") {
			flushMarkdown()
			lang := strings.TrimSpace(strings.TrimPrefix(trimmed, "```"))
			var codeLines []string
			for i+1 < len(lines) {
				i++
				if strings.HasPrefix(strings.TrimSpace(lines[i]), "```") {
					break
				}
				codeLines = append(codeLines, lines[i])
			}
			blocks = append(blocks, LessonBlock{
				Type:     "code",
				Language: lang,
				Code:     strings.Join(codeLines, "\n"),
			})
			continue
		}

		if strings.HasPrefix(trimmed, "$$") {
			flushMarkdown()
			afterOpen := strings.TrimSpace(strings.TrimPrefix(trimmed, "$$"))
			if afterOpen != "" && strings.HasSuffix(afterOpen, "$$") && len(afterOpen) >= 2 {
				latex := strings.TrimSpace(strings.TrimSuffix(afterOpen, "$$"))
				blocks = append(blocks, LessonBlock{
					Type:  "math",
					Latex: latex,
				})
				continue
			}

			var mathLines []string
			if afterOpen != "" {
				mathLines = append(mathLines, afterOpen)
			}
			for i+1 < len(lines) {
				i++
				nextTrim := strings.TrimSpace(lines[i])
				if strings.HasSuffix(nextTrim, "$$") {
					beforeClose := strings.TrimSpace(strings.TrimSuffix(nextTrim, "$$"))
					if beforeClose != "" {
						mathLines = append(mathLines, beforeClose)
					}
					break
				}
				mathLines = append(mathLines, lines[i])
			}
			blocks = append(blocks, LessonBlock{
				Type:  "math",
				Latex: strings.TrimSpace(strings.Join(mathLines, "\n")),
			})
			continue
		}

		if m := calloutRe.FindStringSubmatch(line); m != nil {
			flushMarkdown()
			rawKind := strings.ToUpper(strings.TrimSpace(m[1]))
			title := strings.TrimSpace(m[2])
			var innerLines []string
			for i+1 < len(lines) {
				nextTrim := strings.TrimSpace(lines[i+1])
				if !strings.HasPrefix(nextTrim, ">") {
					break
				}
				i++
				content := strings.TrimPrefix(nextTrim, ">")
				if strings.HasPrefix(content, " ") {
					content = content[1:]
				}
				innerLines = append(innerLines, content)
			}
			innerText := strings.TrimSpace(strings.Join(innerLines, "\n"))
			if rawKind == "SOLUTION" || rawKind == "ANSWER" {
				if title == "" {
					title = "Solution"
				}
				blocks = append(blocks, LessonBlock{
					Type:   "solution_drawer",
					Title:  title,
					Blocks: ParseLessonBlocks(innerText),
				})
			} else {
				kindLower := strings.ToLower(rawKind)
				if title == "" {
					title = rawKind
				}
				blocks = append(blocks, LessonBlock{
					Type:     "callout",
					Kind:     kindLower,
					Title:    title,
					Markdown: innerText,
				})
			}
			continue
		}

		if m := headingRe.FindStringSubmatch(trimmed); m != nil {
			flushMarkdown()
			blocks = append(blocks, LessonBlock{
				Type:  "heading",
				Level: len(m[1]),
				Text:  strings.TrimSpace(m[2]),
			})
			continue
		}

		mdBuf = append(mdBuf, line)
	}

	flushMarkdown()
	return blocks
}

func cardDependencies(card *CompiledCard) []string {
	seen := make(map[string]struct{}, len(card.Prerequisites)+len(card.ComposedOf))
	deps := make([]string, 0, len(card.Prerequisites)+len(card.ComposedOf))
	for _, id := range card.Prerequisites {
		if id == "" || id == card.ID {
			continue
		}
		if _, ok := seen[id]; !ok {
			seen[id] = struct{}{}
			deps = append(deps, id)
		}
	}
	for _, id := range card.ComposedOf {
		if id == "" || id == card.ID {
			continue
		}
		if _, ok := seen[id]; !ok {
			seen[id] = struct{}{}
			deps = append(deps, id)
		}
	}
	return deps
}

func titleFromID(id string) string {
	parts := strings.FieldsFunc(id, func(r rune) bool {
		return r == '-' || r == '_'
	})
	for i, p := range parts {
		if len(p) > 0 {
			parts[i] = strings.ToUpper(p[:1]) + p[1:]
		}
	}
	if len(parts) == 0 {
		return id
	}
	return strings.Join(parts, " ")
}

func ensureNonNilSlices(card *CompiledCard) {
	if card.Tags == nil {
		card.Tags = []string{}
	}
	if card.LessonTags == nil {
		card.LessonTags = []string{}
	}
	if card.Prerequisites == nil {
		card.Prerequisites = []string{}
	}
	if card.ComposedOf == nil {
		card.ComposedOf = []string{}
	}
	if card.Related == nil {
		card.Related = []string{}
	}
	if card.UsedBy == nil {
		card.UsedBy = []string{}
	}
	if card.Widgets == nil {
		card.Widgets = map[string]any{}
	}
	if card.Blocks == nil {
		card.Blocks = []LessonBlock{}
	}
}

func ComputeTiersAndUsedBy(cards map[string]*CompiledCard) {
	existingIDs := make([]string, 0, len(cards))
	for id := range cards {
		existingIDs = append(existingIDs, id)
	}
	sort.Strings(existingIDs)

	for _, id := range existingIDs {
		card := cards[id]
		ensureNonNilSlices(card)
		for _, depID := range cardDependencies(card) {
			dep, ok := cards[depID]
			if !ok {
				dep = &CompiledCard{
					ID:            depID,
					Title:         titleFromID(depID),
					Status:        "external_stub",
					IsExternal:    true,
					Tier:          0,
					Tags:          []string{},
					Prerequisites: []string{},
					ComposedOf:    []string{},
					Related:       []string{},
					UsedBy:        []string{},
					Widgets:       map[string]any{},
					Blocks:        []LessonBlock{},
				}
				cards[depID] = dep
			}
			ensureNonNilSlices(dep)
			found := false
			for _, u := range dep.UsedBy {
				if u == card.ID {
					found = true
					break
				}
			}
			if !found {
				dep.UsedBy = append(dep.UsedBy, card.ID)
			}
		}
	}

	for _, card := range cards {
		ensureNonNilSlices(card)
		sort.Strings(card.UsedBy)
	}

	memo := make(map[string]int, len(cards))
	visiting := make(map[string]bool)

	var computeTier func(id string) int
	computeTier = func(id string) int {
		if t, ok := memo[id]; ok {
			return t
		}
		if visiting[id] {
			return 0
		}
		card, ok := cards[id]
		if !ok {
			return 0
		}
		deps := cardDependencies(card)
		if len(deps) == 0 {
			memo[id] = 0
			return 0
		}
		visiting[id] = true
		maxDep := -1
		for _, depID := range deps {
			if _, exists := cards[depID]; !exists {
				continue
			}
			t := computeTier(depID)
			if t > maxDep {
				maxDep = t
			}
		}
		delete(visiting, id)
		tier := 0
		if maxDep >= 0 {
			tier = maxDep + 1
		}
		memo[id] = tier
		return tier
	}

	for id, card := range cards {
		card.Tier = computeTier(id)
	}
}

func BuildPrereqTree(rootID string, cards map[string]*CompiledCard, useHasse bool) *PrereqTreeGraph {
	if _, ok := cards[rootID]; !ok {
		return nil
	}

	reachable := make(map[string]bool)
	dagAdj := make(map[string][]string)
	dagEdgeSeen := make(map[[2]string]bool)
	cycleEdgeSeen := make(map[[2]string]bool)
	cycleEdges := make([][2]string, 0)
	inStack := make(map[string]bool)

	var dfs func(u string)
	dfs = func(u string) {
		reachable[u] = true
		inStack[u] = true
		card := cards[u]
		if card != nil {
			for _, v := range cardDependencies(card) {
				if _, ok := cards[v]; !ok {
					continue
				}
				edge := [2]string{u, v}
				if inStack[v] {
					if !cycleEdgeSeen[edge] {
						cycleEdgeSeen[edge] = true
						cycleEdges = append(cycleEdges, edge)
					}
					continue
				}
				if !dagEdgeSeen[edge] {
					dagEdgeSeen[edge] = true
					dagAdj[u] = append(dagAdj[u], v)
				}
				if !reachable[v] {
					dfs(v)
				}
			}
		}
		delete(inStack, u)
	}
	dfs(rootID)

	finalAdj := make(map[string][]string, len(reachable))
	for id := range reachable {
		finalAdj[id] = []string{}
	}

	if useHasse {
		reachMemo := make(map[string]map[string]bool, len(reachable))
		var getReachable func(u string) map[string]bool
		getReachable = func(u string) map[string]bool {
			if r, ok := reachMemo[u]; ok {
				return r
			}
			res := make(map[string]bool)
			for _, v := range dagAdj[u] {
				res[v] = true
				for w := range getReachable(v) {
					res[w] = true
				}
			}
			reachMemo[u] = res
			return res
		}

		for u, neighbors := range dagAdj {
			for _, v := range neighbors {
				redundant := false
				for _, w := range neighbors {
					if w == v {
						continue
					}
					if getReachable(w)[v] {
						redundant = true
						break
					}
				}
				if !redundant {
					finalAdj[u] = append(finalAdj[u], v)
				}
			}
		}
	} else {
		for u, neighbors := range dagAdj {
			finalAdj[u] = append([]string(nil), neighbors...)
		}
	}

	for u := range finalAdj {
		sort.Strings(finalAdj[u])
	}

	// Longest path from rootID assigns each node its layer index (root at layer 0).
	layerMemo := make(map[string]int, len(reachable))
	layerMemo[rootID] = 0

	// Relax edges in topological / iterative order since finalAdj is a DAG.
	nodeIDs := make([]string, 0, len(reachable))
	for id := range reachable {
		nodeIDs = append(nodeIDs, id)
	}
	sort.Strings(nodeIDs)

	for iter := 0; iter < len(nodeIDs); iter++ {
		changed := false
		for _, u := range nodeIDs {
			uLayer, ok := layerMemo[u]
			if !ok {
				continue
			}
			for _, v := range finalAdj[u] {
				if cur, exists := layerMemo[v]; !exists || uLayer+1 > cur {
					layerMemo[v] = uLayer + 1
					changed = true
				}
			}
		}
		if !changed {
			break
		}
	}

	maxLayer := 0
	for _, id := range nodeIDs {
		if l, ok := layerMemo[id]; ok && l > maxLayer {
			maxLayer = l
		}
	}

	layers := make([][]string, maxLayer+1)
	for i := range layers {
		layers[i] = []string{}
	}
	for _, id := range nodeIDs {
		l := layerMemo[id]
		layers[l] = append(layers[l], id)
	}
	for i := range layers {
		sort.Strings(layers[i])
	}

	parentMap := make(map[string][]string, len(reachable))
	childMap := make(map[string][]string, len(reachable))
	edges := make([][2]string, 0)
	for _, u := range nodeIDs {
		for _, v := range finalAdj[u] {
			edges = append(edges, [2]string{u, v})
			childMap[u] = append(childMap[u], v)
			parentMap[v] = append(parentMap[v], u)
		}
	}

	const (
		nodeW = 176.0
		nodeH = 46.0
		hGap  = 28.0
		vGap  = 86.0
	)

	nodes := make(map[string]TreeNode, len(reachable))
	for layerIdx := 0; layerIdx <= maxLayer; layerIdx++ {
		layerIDs := layers[layerIdx]
		n := len(layerIDs)
		totalW := float64(n)*nodeW + float64(max(0, n-1))*hGap
		for posIdx, id := range layerIDs {
			x := -totalW/2.0 + float64(posIdx)*(nodeW+hGap) + nodeW/2.0
			y := float64(layerIdx) * (nodeH + vGap)
			parents := parentMap[id]
			if parents == nil {
				parents = []string{}
			}
			children := childMap[id]
			if children == nil {
				children = []string{}
			}
			sort.Strings(parents)
			sort.Strings(children)
			nodes[id] = TreeNode{
				Layer:       layerIdx,
				X:           math.Round(x*100) / 100,
				Y:           math.Round(y*100) / 100,
				Width:       nodeW,
				Height:      nodeH,
				IsLeafBasic: len(children) == 0,
				ParentIDs:   parents,
				ChildIDs:    children,
			}
		}
	}

	return &PrereqTreeGraph{
		RootID:     rootID,
		MaxLayer:   maxLayer,
		Layers:     layers,
		Nodes:      nodes,
		Edges:      edges,
		CycleEdges: cycleEdges,
	}
}

func CompileMap(name string, pathLabel string, source string, rawCards []RawConceptCard, loadErr string) MapBundle {
	cards := make(map[string]*CompiledCard, len(rawCards))
	for _, raw := range rawCards {
		id := strings.TrimSpace(raw.ID)
		if id == "" {
			continue
		}
		title := strings.TrimSpace(raw.Title)
		if title == "" {
			title = titleFromID(id)
		}
		status := strings.TrimSpace(raw.Status)
		if status == "" {
			status = "skeleton"
		}
		widgets := raw.Widgets
		if widgets == nil {
			widgets = map[string]any{}
		}
		card := &CompiledCard{
			ID:            id,
			Title:         title,
			Domain:        raw.Domain,
			Description:   raw.Description,
			Role:          raw.Role,
			DepthTier:     raw.DepthTier,
			Status:        status,
			Foundational:  raw.Foundational,
			InScope:       raw.InScope,
			IsExternal:    status == "external_stub",
			Tier:          0,
			Tags:          append([]string{}, raw.Tags...),
			LessonTags:    append([]string{}, raw.LessonTags...),
			Prerequisites: append([]string{}, raw.Prerequisites...),
			ComposedOf:    append([]string{}, raw.ComposedOf...),
			Related:       append([]string{}, raw.Related...),
			UsedBy:        []string{},
			Widgets:       widgets,
			Blocks:        ParseLessonBlocks(raw.Lesson),
			FilePath:      raw.FilePath,
		}
		ensureNonNilSlices(card)
		cards[id] = card
	}

	ComputeTiersAndUsedBy(cards)

	var defaultRootID *string
	if _, ok := cards["index"]; ok {
		root := "index"
		defaultRootID = &root
	} else if len(cards) > 0 {
		var authored []*CompiledCard
		for _, c := range cards {
			if c.Status == "generated" || c.Status == "edited" {
				authored = append(authored, c)
			}
		}
		if len(authored) > 0 {
			sort.Slice(authored, func(i, j int) bool {
				if authored[i].Tier != authored[j].Tier {
					return authored[i].Tier > authored[j].Tier
				}
				return authored[i].ID < authored[j].ID
			})
			root := authored[0].ID
			defaultRootID = &root
		} else {
			ids := make([]string, 0, len(cards))
			for id := range cards {
				ids = append(ids, id)
			}
			sort.Strings(ids)
			root := ids[0]
			defaultRootID = &root
		}
	}

	sortedIDs := make([]string, 0, len(cards))
	for id := range cards {
		sortedIDs = append(sortedIDs, id)
	}
	sort.Strings(sortedIDs)

	trees := make(map[string]PrereqTreeGraph, len(sortedIDs))
	for _, id := range sortedIDs {
		if g := BuildPrereqTree(id, cards, true); g != nil {
			trees[id] = *g
		}
	}

	return MapBundle{
		Name:          name,
		Path:          pathLabel,
		Source:        source,
		Error:         loadErr,
		DefaultRootID: defaultRootID,
		Cards:         cards,
		Trees:         trees,
	}
}
