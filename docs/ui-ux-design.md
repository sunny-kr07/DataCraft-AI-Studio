# UI/UX Design Specification
## DataCraft AI Studio — Forest Green Analytics Workspace

## 1. Design direction
Premium, calm, minimal SaaS analytics inspired by the supplied references: layered workspace panels, rounded cards, clean financial-dashboard grids, soft shadows, restrained blur, and a forest-green/sage/mint palette. Prioritize clarity and task flow over decoration.

## 2. Color tokens
- `forest-950`: `#051F20`
- `emerald-950`: `#0B2B26`
- `forest-900`: `#163832`
- `emerald-800`: `#235347`
- `sage-400`: `#8EB69B`
- `mint-100`: `#DAF1DE`
- `canvas`: `#F8FAF8`
- `surface`: `#FFFFFF`
- `text-primary`: `#172522`
- `text-secondary`: `#718078`
- `border`: `#E4EBE5`
- `warning`: restrained amber; `danger`: accessible red; `success`: forest/emerald

## 3. Typography and spacing
- Use a modern sans-serif such as Inter or Geist.
- Clear hierarchy: page title, section title, card title, body, metadata.
- Use a consistent spacing scale based on 4px/8px increments.
- Main content max width should preserve readable line lengths.
- Use whitespace to group related information; avoid excessive dividers.

## 4. Shape, elevation, and motion
- Cards: 16–24px radius, thin border, subtle shadow.
- Buttons and inputs: 10–14px radius.
- Sidebar: collapsible; deep-green surface or light surface with green active state. Choose one consistently; preferred direction is a light sidebar with dark-green active navigation to preserve the reference's airy feel.
- Use blur only for floating overlays and dialogs, not every card.
- Motion: 150–240ms transitions, reduced-motion support, subtle chart entry, hover and focus feedback.
- Never animate important data in a way that reduces legibility.

## 5. Navigation
Sidebar:
- Overview
- Data Workspace
- Data Quality
- Cleaning Studio
- Analytics
- AI Analyst
- Insights & Reports
- History
- Settings

Include brand mark, collapse control, active item indicator, optional dataset switcher, and user/settings area. On mobile, use a drawer.

## 6. Reusable components
- `AppShell`
- `SidebarNav`
- `TopBar`
- `DatasetSwitcher`
- `UploadDropzone`
- `MetricCard`
- `QualityScoreCard`
- `IssueList`
- `CleaningRecommendationCard`
- `BeforeAfterPreview`
- `DataPreviewTable`
- `ChartCard`
- `InsightCard`
- `AnalysisModeSelector`
- `ChatMessage`
- `ResultTable`
- `SqlInspector`
- `ExecutionDetails`
- `ExportMenu`
- `Toast`
- `Skeleton`
- `EmptyState`
- `ErrorState`
- `ConfirmDialog`

## 7. Interaction principles
- Always show loading, empty, success, and error states.
- Keep destructive operations behind a preview and confirmation.
- Make approval/rejection explicit and reversible when possible.
- Use toasts for lightweight confirmation, not as the only source of important information.
- Use tooltips for technical labels and accessible names for icon-only buttons.
- Ensure keyboard navigation, visible focus rings, and accessible contrast.
- Tables should support horizontal overflow, sticky headers when useful, sorting, and pagination for large results.
- Provide copy/download actions for SQL and results.

## 8. AI Analyst UX
- Center conversation with a persistent composer.
- Context panel shows active dataset, columns, filters, and sample questions.
- Right panel can show SQL/tool details and execution metadata.
- Mode selector: `Auto`, `Tool-based`, `SQL`.
- Each response can show a method badge, result table/chart, evidence, warnings, and suggested follow-ups.
- Stream only the explanation text if supported; do not display partial numbers as final results.
- Never make fabricated output look like a successful calculation.

## 9. Responsive behavior
- Desktop: full sidebar, central workspace, optional detail panel.
- Tablet: collapsible sidebar, two-column cards.
- Mobile: single column, bottom/drawer navigation, stacked metrics, horizontally scrollable tables, full-width composer.

## 10. Accessibility and trust
- Meet WCAG AA contrast where feasible.
- Do not rely on color alone for status.
- Respect `prefers-reduced-motion`.
- Use plain-language errors.
- Explain that unusual values are potential anomalies, not necessarily errors.
- Distinguish calculated evidence from AI-generated interpretation.
