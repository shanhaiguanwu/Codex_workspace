---
name: "FileLens · 纸间"
description: "A quiet native Windows reader with pure black and white chrome."
colors:
  ink: "#000000"
  paper: "#FFFFFF"
typography:
  brand:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "19pt"
    fontWeight: 400
  title:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "18pt"
    fontWeight: 400
  reading:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "11pt"
    fontWeight: 400
  code:
    fontFamily: "Consolas"
    fontSize: "11pt"
    fontWeight: 400
  ui:
    fontFamily: "Microsoft YaHei UI"
    fontSize: "9pt"
    fontWeight: 400
rounded:
  square: "0px"
spacing:
  text-inset: "8px"
  workspace-block: "12px"
  sidebar-inset: "16px"
  workspace-inline: "20px"
components:
  button:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.square}"
    height: "36px"
  button-inverse:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.paper}"
    typography: "{typography.ui}"
    rounded: "{rounded.square}"
  button-disabled:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.ui}"
    rounded: "{rounded.square}"
  sidebar:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    width: "188px"
    padding: "{spacing.sidebar-inset}"
  heading:
    height: "78px"
  information:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    width: "252px"
  reading-sheet:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    typography: "{typography.reading}"
    rounded: "{rounded.square}"
    padding: "8px 12px 8px 0px"
---

# Design System: FileLens · 纸间

## Overview

**Creative North Star: "纸间"**

The interface behaves like the quiet space around a document. Pure white surfaces, black text and thin structural lines make the content the strongest presence. Navigation stays compact, and secondary information appears only when requested.

This is a native Windows .NET Framework WinForms application. System typography supports familiar reading and operation; the document retains its own colors and formatting. The system uses no decorative imagery or animation.

**Key Characteristics:**
- Pure black and white application chrome.
- A reading area that receives the remaining window space.
- Flat, square controls with explicit interaction states.
- On-demand document information.

## Colors

Ink provides text, structure and active emphasis; paper provides the continuous background. Both are normative frontmatter tokens.

### Primary
- **Ink:** Text, separators, page outlines, charts and inverse button backgrounds. Secondary labels remain ink; hierarchy comes from size and placement rather than gray.

### Neutral
- **Paper:** Workspace, navigation, reading canvas and inverse button text.

**The Chrome Boundary Rule.** Use only ink and paper for application-owned chrome; preserve the source document's colors. Native OS window frames, dialogs, text rendering and scrollbars follow Windows settings.

Syntax highlighting applies to C, C++, C#, Java, Kotlin, Go, Rust, Python, PHP, Lua, JavaScript, TypeScript, JSX, TSX, JSON, JSONC, YAML, HTML, CSS, XML, SQL, Bash, PowerShell, and Markdown source text. Keywords, directives, tag names, Boolean values, null literals, and CSS selectors use #344B85. Attribute names, configuration keys, CSS property names, XML CDATA delimiters, Bash, PowerShell, and PHP variables, Java and Kotlin annotations, and Kotlin template markers use #654678. Strings, characters, regular expressions, property values, and XML CDATA content use #245A43. Comments use #59616B, and numbers and CSS dimensions use #814C2D. The line-number gutter uses ink and paper. Selection and high-contrast source colors follow Windows.

## Typography

Microsoft YaHei UI supplies the brand, title, UI labels and adaptive reading text. Consolas preserves alignment for code, byte views and fixed-column content. Use the frontmatter's role sizes and regular weights; WinForms controls measure their own line height. No web font or fixed web line-height is part of this system.

The brand and document title are distinct roles. Reading text is larger than UI labels, while metadata keeps the UI role. Diagnostic chart annotations and the sidebar footer use smaller source-local sizes; they are not a general-purpose body-text scale. Original document typography belongs to the content.

## Layout

The sidebar docks left; the heading docks above the reading area. The workspace uses the inline and block inset tokens. The reading sheet fills the remaining space. Its frontmatter padding uses the native WinForms order: left, top, right, bottom.

The window starts at 1180 × 800 and has a minimum size of 760 × 560, with DPI scaling enabled. These are native window dimensions, not CSS breakpoints. Reading and zoom tool rows wrap at narrower widths. Titles and metadata ellipsize instead of forcing the window wider; recent-file navigation scrolls within its available height.

The information panel docks right, starts closed and scrolls independently when opened. Its inset separates it from the document without adding a shaded card. The user may close it to regain reading width.

**The Reading First Rule.** Give unused space to the document and disclose secondary information on demand.

## Elevation & Depth

There are no application shadows, gradients or tonal surface layers. Thin black rules separate navigation and reading areas; continuous document pages sit on a white canvas with black outlines. Native OS frames and scrollbars retain their system appearance. Interaction changes are immediate, with no decorative transitions or animation.

## Shapes

Application panels and custom controls are square. Default action buttons are borderless; one-pixel strokes supply structural separators and document-page outlines. Disabled action buttons receive dotted outlines. Keyboard focus receives an inset dotted focus rectangle, including on inverse buttons.

## Components

### Buttons

Quiet text actions become explicit on interaction. Default buttons use paper and ink; hover and selected actions use the inverse assignment. The open-file action is inverse at rest. Shared buttons use the frontmatter height by default; source-defined compact tool actions override it. Text has an inset on both sides and ellipsizes when needed.

Disabled buttons remain readable using ink on paper and a dotted boundary; do not encode disability using gray. Keyboard focus is visible through the native focus rectangle. Preserve accessible action names and existing shortcuts.

### Inputs / Fields

Find and page-jump fields remain native TextBox controls with their native borders, caret, selection and keyboard behavior. Find uses Enter and Shift+Enter to move through results; page jump uses Enter. These controls are not custom web inputs and do not introduce a new visual family.

### Navigation

The sidebar groups opening, same-directory actions and recent files. Current recent-file selection is inverse. Previous/next actions preserve disabled states at boundaries. The compact layout remains a desktop sidebar rather than switching to a mobile navigation pattern.

### Reading Sheet

One continuous white reading surface contains adaptive text or original document pages. A top rule separates it from the heading. Reading, find, zoom and pagination controls appear according to the available content and state; preserve all existing preview, copying, OCR and navigation behaviors. Continuous original pages use black outlines without shadows; source content keeps its colors.

### Document Information

An explicit toggle reveals file details, diagnostics and the byte chart. The panel has its own scroll area so its lower content remains reachable at the minimum window size. Its chart uses black marks and labels on white.

## Do's and Don'ts

### Do:
- Do preserve source document colors, formatting and existing reader capabilities.
- Do give remaining window space to reading and keep information available on demand.
- Do keep hover, selection, disability and keyboard focus distinguishable in black and white.
- Do use native WinForms layout, DPI scaling and system control behavior.

### Don't:
- Don't introduce gray, tinted surfaces or colored accents into application-owned chrome.
- Don't add shadows, gradients, rounded cards or decorative animation.
- Don't hide or remove existing actions to make the interface appear simpler.
- Don't treat native OS decoration or source document colors as application palette tokens.
