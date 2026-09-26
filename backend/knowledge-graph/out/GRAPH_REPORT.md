# Knowledge Graph Report - PAN-OS shell_exec impact  (2026-09-26)

## Corpus Check
- cluster-only mode — file stats not available

## Summary
- 650 nodes · 879 edges · 24 communities (8 shown, 16 thin omitted)
- Extraction: 80% EXTRACTED · 20% INFERRED · 0% AMBIGUOUS · INFERRED: 176 edges (avg confidence: 0.8)
- Token cost: 1,583 input · 209 output

## Community Hubs (Navigation)
- Utility Helper Functions
- Backend Device Management
- Session XML Request
- XML Config Utilities
- PDF Localization Layer
- PDF Image and Line
- Runtime Environment Info
- Report Definition Builder
- PDF Axis Configuration
- PDF Bar Chart
- Custom Report Definitions
- Report Generation Logic
- PDF Base Object
- Blank PDF Creation
- PDF Component Layout
- PDF Layer Widgets
- PDF Chart Widgets
- PDF Text Rendering
- Custom Report Categories
- Tree Menu Extensions
- PDF Page Management
- PDF Printer Direct
- PDF Formatters
- Report2 Module

## God Nodes (most connected - your core abstractions)
1. `Util` - 130 edges
2. `XmlRequest` - 74 edges
3. `Backend` - 67 edges
4. `Runtime` - 52 edges
5. `Xml` - 46 edges
6. `Session` - 45 edges
7. `CustomReport` - 29 edges
8. `Report` - 25 edges
9. `PdfBaseObject` - 24 edges
10. `PdfLayer` - 22 edges

## Surprising Connections (you probably didn't know these)
- `getAppCompletions()` --calls--> `Backend`  [INFERRED]
  CustomReport.php → Backend.php
- `getVsysCompletions()` --calls--> `Backend`  [INFERRED]
  CustomReport.php → Backend.php
- `getAppCompletions()` --calls--> `XmlRequest`  [INFERRED]
  CustomReport.php → XmlRequest.php
- `getVsysCompletions()` --calls--> `Runtime`  [INFERRED]
  CustomReport.php → Runtime.php
- `getVsysCompletions()` --calls--> `Util`  [INFERRED]
  CustomReport.php → Util.php

## Import Cycles
- None detected.

## Communities (24 total, 16 thin omitted)

### Community 4 - "PDF Localization Layer"
Cohesion: 0.06
Nodes (5): LayeredPDF, Localization, PanPDF, PredefinedPDF, UnitedTablePDF

### Community 5 - "PDF Image and Line"
Cohesion: 0.05
Nodes (7): PdfImage, PdfLine, PdfObject, PdfRectangle, PdfRoundedRectangle, PdfTable, PdfTableWidget

### Community 7 - "Report Definition Builder"
Cohesion: 0.06
Nodes (5): ReportDefinition, ReportDefinitions, RiskTrendDefinition, ReportReader, WidgetPDF

### Community 8 - "PDF Axis Configuration"
Cohesion: 0.07
Nodes (3): PdfAxis, PdfXAxis, PdfYAxis

### Community 9 - "PDF Bar Chart"
Cohesion: 0.08
Nodes (5): PdfBarChart, PdfChart, PdfLineChart, PdfPieChart, PdfXYChart

### Community 13 - "Blank PDF Creation"
Cohesion: 0.14
Nodes (3): BlankPDF, PDF, tFPDF

### Community 16 - "PDF Chart Widgets"
Cohesion: 0.12
Nodes (4): PdfBarChartWidget, PdfChartWidget, PdfLineChartWidget, PdfPieChartWidget

### Community 18 - "Custom Report Categories"
Cohesion: 0.27
Nodes (3): CategoryCompletion, getAppCompletions(), getVsysCompletions()

## Knowledge Gaps
- **1 isolated node(s):** `Report2`
  These have ≤1 connection - possible missing edges or undocumented components.
- **16 thin communities (<3 nodes) omitted from report** — query the knowledge graph to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `Util` connect `Utility Helper Functions` to `Backend Device Management`, `Session XML Request`, `XML Config Utilities`, `PDF Localization Layer`, `Runtime Environment Info`, `Report Definition Builder`, `PDF Axis Configuration`, `PDF Bar Chart`, `Report Generation Logic`, `PDF Component Layout`, `PDF Layer Widgets`, `PDF Chart Widgets`, `Custom Report Categories`?**
  _High betweenness centrality (0.651) - this node is a cross-community bridge._
- **Why does `PdfComponent` connect `PDF Component Layout` to `PDF Axis Configuration`, `PDF Base Object`, `PDF Image and Line`?**
  _High betweenness centrality (0.197) - this node is a cross-community bridge._
- **Why does `PdfObject` connect `PDF Image and Line` to `PDF Chart Widgets`, `PDF Bar Chart`, `PDF Component Layout`, `PDF Text Rendering`?**
  _High betweenness centrality (0.164) - this node is a cross-community bridge._
- **Are the 37 inferred relationships involving `Util` (e.g. with `.changePasswordIfRequired()` and `.getJson()`) actually correct?**
  _`Util` has 37 INFERRED edges - model-reasoned connections that need verification._
- **Are the 32 inferred relationships involving `XmlRequest` (e.g. with `.allDeviceGroups()` and `.allSharedGateways()`) actually correct?**
  _`XmlRequest` has 32 INFERRED edges - model-reasoned connections that need verification._
- **Are the 29 inferred relationships involving `Backend` (e.g. with `.getURLCategories()` and `getAppCompletions()`) actually correct?**
  _`Backend` has 29 INFERRED edges - model-reasoned connections that need verification._
- **Are the 17 inferred relationships involving `Runtime` (e.g. with `.allVsys()` and `.databaseNameDisplayName()`) actually correct?**
  _`Runtime` has 17 INFERRED edges - model-reasoned connections that need verification._