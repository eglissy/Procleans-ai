# ProcLens — Design System Specification

> Visual and interaction specification for ProcLens Credit Operations (`Swiss Minimalism` app shell, Banking/Finance light tokens, optional OLED dark mode, WCAG 2.2 AA).

## Layout & Architecture
- **Pattern:** App Shell (`Sidebar Rail > Page Header Toolbar > KPI Strip > Filterable Data Tables / Charts > Slide-Over Detail Drawer`).
- **Visual Style:** Swiss Minimalism (`clean 1px borders`, `zero decorative gradients`, `zero emoji icons`, `single primary CTA per toolbar`, `tabular numeric alignment`).

## Color Tokens
### Light Mode (Default — Banking / Traditional Finance)
- `--color-background`: `#F8FAFC`
- `--color-card`: `#FFFFFF`
- `--color-foreground`: `#020617`
- `--color-primary`: `#0F172A` (`--color-on-primary: #FFFFFF`)
- `--color-secondary`: `#1E3A8A` (`--color-on-secondary: #FFFFFF`)
- `--color-accent`: `#A16207` (`--color-on-accent: #FFFFFF`, WCAG AA verified)
- `--color-muted`: `#E8ECF1` (`--color-muted-foreground: #475569`)
- `--color-border`: `#E2E8F0`
- `--color-destructive`: `#DC2626`
- `--color-success`: `#15803D`

### Dark Mode (Optional Toggle — OLED Analytics)
- `--color-background`: `#020617`
- `--color-card`: `#0E1223`
- `--color-foreground`: `#F8FAFC`
- `--color-primary`: `#F8FAFC` (`--color-on-primary: #0F172A`)
- `--color-secondary`: `#1E293B`
- `--color-accent`: `#22C55E` (`--color-on-accent: #0F172A`)
- `--color-muted`: `#1A1E2F` (`--color-muted-foreground: #94A3B8`)
- `--color-border`: `#334155`
- `--color-destructive`: `#EF4444`

## Typography
- **Body:** `Fira Sans` (400 / 500 / 600 / 700, `line-height: 1.5`)
- **Data / Monospace / Technical Labels:** `Fira Code` (400 / 500 / 600, `font-variant-numeric: tabular-nums`)

## Accessibility & UX Guarantees (WCAG 2.2 AA)
- Skip-to-main-content link & sequential heading hierarchy (`h1 -> h2`).
- Visible `:focus-visible` focus rings (`2px solid var(--color-ring)`, `2px` offset) & `scroll-padding-top`.
- Modal & slide-over drawer focus trapping (`Tab`/`Shift+Tab`), `Escape` close, and return-focus to trigger element.
- Non-color status redundancy (icon/symbol + text label on every severity badge).
- `aria-live="polite"` status announcements, loading skeletons (`CLS < 0.1`), and `@media (prefers-reduced-motion: reduce)`.
