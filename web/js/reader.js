// <~>
// Renders the Lesson Reader pane: inline markdown and wiki-links ([[id|label]]),
// markdown tables/lists/paragraphs, structured lesson blocks, metadata chip groups,
// and navigation breadcrumbs. Extracted from web/app.js.
// <~>

import { $, escapeHtml, state } from "./state.js";
import {
	createDiagramWidget,
	createQuizWidget,
	createStepperWidget,
} from "./widgets.js";

export function renderInlineMarkdown(text) {
	// move exact implementation from web/app.js :: renderInlineMarkdown
}

export function renderMarkdownBlockHtml(markdown) {
	// move exact implementation from web/app.js :: renderMarkdownBlockHtml
}

export function renderLessonBlock(block, card) {
	// move exact implementation from web/app.js :: renderLessonBlock
}

export function createChipSection(title, ids, onNavigate) {
	// move exact implementation from web/app.js :: createChipSection
	// invoke onNavigate(id) when a concept chip is clicked
}

export function renderLessonReader(onNavigate) {
	// move exact implementation from web/app.js :: renderLessonReader
	// route inline [[concept]] link clicks, breadcrumbs, and chip clicks to onNavigate
}
