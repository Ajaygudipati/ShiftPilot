# ShiftPilot design system

## Visual tokens

The global tokens live in `frontend/src/design-system.css`. Geist Variable (`--font-sans`) is used for interface text; Geist Mono (`--font-mono`) is used for aliases, timestamps, numerals, badges, table headings and operational values. Both are bundled locally with `font-display: swap`.

Light and dark themes share the same component rules. `--page` and `body::before` define the pastel or navy-violet mesh canvas. `--glass-bg`, `--glass-bg-strong`, `--glass-border`, `--glass-shadow` and `--glass-blur` define frosted surfaces. Ink tokens cover canvas, glass, accent and dark surfaces, with muted and faint variants. `--accent` remains ShiftPilot's burgundy. Radius tokens are `--radius-card` (30px), `--radius-nested` (22px), and `--radius-pill` (999px).

## Glass recipe

Use the shared `.panel` or `.operational-card` surface for major page sections. Nested controls use `--glass-soft` and a thin `--glass-edge`. The table wrappers remain crisp, with no blur layer inside scrolling lists; their sticky headers use a translucent fill. The sidebar and top bar use the same glass tokens. A solid near-black pill is reserved for primary actions and selected navigation.

## Motion and accessibility

Motion uses `--ease`, `--ease-spring`, and the micro, standard and page duration tokens. Page cards fade and rise, shift checks pop in, and hover states lift with transform-only motion. Theme changes use the View Transitions API where available. Framer Motion honors the system reduced-motion preference; CSS disables ambient drift and lifts for reduced-motion users. Focus rings remain visible, shift buttons expose `aria-pressed`, and data figures use tabular numerals.

## Component usage

- **Shell / navigation:** floating translucent workspace rail, retained workspace switcher and all five current navigation items; the rail can collapse and reveal its labels on hover.
- **Header:** breadcrumb, live date/time chip and circular theme control, all using shared glass tokens.
- **Shift cards:** three accessible shift choices with selected accent treatment and animated check.
- **Panels and stat cards:** `.panel`, `.operational-card`, `.metric`, and `.overview-card` use the same radius, border, highlight and shadow language.
- **Tables and badges:** tables preserve their existing data and actions; sticky headers, hairline dividers, mono data and tinted status pills use theme-aware tokens.
- **Inputs and buttons:** form controls inherit Geist and primary actions use black pills; secondary actions use glass pills.

## Page before/after notes

| Page | Before | After |
| --- | --- | --- |
| Generate assignments | Compact, mostly opaque panels and small labels. | Larger page heading, floating mesh-and-glass shell, rounded shift cards, readable availability and schedule panels, count-up metrics and pill actions. Allocation, schedules and save behavior are unchanged. |
| Overview | Smaller welcome card and metric grid with varied corner radii. | Larger airy welcome section, shared glass panels and consistent data typography. Existing dashboard content and links remain. |
| Roster management | Dense workbook controls and grid with small square edges. | Rounded workbook and mapping sections, a darker slate roster grid, smooth scrolling, a pinned header plus analyst identity columns, mono date/shift figures, and clearer controls. Upload, filters and export behavior remain. |
| Analyst directory | Basic list treatment. | Read-only directory sits in a glass panel with clearer search, mono aliases, and accessible status pills. Existing search and data source remain. |
| Weekly history | Dense archive filters and table. | Filters and history table use nested glass, more legible spacing, mono dates/versions and status pills. Existing filters remain. |
| Shift Notes | Plain form and history list. | Glass form, rounded inputs and clearer notes history while preserving save and load behavior. |
| Task configuration | Compact configuration table. | Larger bordered panel, legible table headers, mono schedule data, and consistent inputs; task settings/API behavior remain. |
| Settings | Plain service status text. | Service information is presented in the same rounded glass panel and theme palette. Existing API data remains. |
