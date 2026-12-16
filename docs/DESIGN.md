# Mersal design system — "Nile Night"

> Owner: Member 4. Implemented in `public/css/style.css` (all values are CSS variables at the top of the file).

## Identity

- **Name:** Mersal (مرسال), Egyptian Arabic for *the messenger*: the person trusted to carry your words to the right place.
- **Logo:** a winged envelope. The teal envelope is the message; the wing is the delivery; the **gold flap** is the promise that it arrives (the same gold as the ✓✓ tick).
- **Mood:** a calm Egyptian night on the Nile. Ink-blue sky with scattered stars, Nile teal for everything you can act on, sand gold for the moments that matter.

## Colour

| Role | Nile Night (dark) | Nile Dawn (light) | Used for |
|---|---|---|---|
| Background | `#0F1A2B` | `#F6F2EA` | screens |
| Surface | `#172438` | `#FFFFFF` | cards, sheets, received bubbles (dark `#1C2B42`) |
| Ink | `#EAF0F7` | `#13213A` | main text |
| Ink 2 | `#A3B3C7` | `#5A6A82` | secondary text |
| Accent (Nile teal) | `#2EC4B6` | `#0B7F76` | buttons, links, focus, online, sent bubbles |
| Gold (sand) | `#E9C46A` | `#A8791F` | ✓✓ delivered, day labels, section titles, logo flap |
| My bubble | `#145553` | `#D7F0EC` | outgoing messages |
| Danger / warning | `#F4777F` / `#F2A65A` | `#C2413A` / `#B8651E` | failed message / reconnecting banner |

- Contrast was checked: main text ≥ 7:1, secondary text and message times ≥ 4.5:1, ticks ≥ 3:1.
- Eight avatar colours, one per person (chosen from a hash of the name, so it never changes). Avatars are tinted discs: the colour shows in the initials and a 18 % wash.
- Backgrounds are flat (no gradients). The star field is two SVG tiles of 311 px and 197 px, so the pattern never visibly repeats.

## Type, spacing, radius

- **Manrope** only, bundled in `public/fonts` (works on a hotspot without internet). Arabic text falls back to the phone's Arabic font. No italics, no weight above 700.
- Sizes only: 12 · 14 · 16 · 18 · 20 · 24 · 30 px (message text 16/24, names 16 bold, titles 24–30 bold with −0.02em tracking).
- Spacing only: 2 · 4 · 8 · 12 · 16 · 24 · 32 · 40 · 48 · 64 px.
- Radius only: 4 · 6 · 8 · 12 · 16 · 24 · full. Nested shapes use *inner = outer − gap* (e.g. segmented control 12 → thumb 8).
- Icons: **Phosphor** (bold weight), stored once as an SVG sprite inside `index.html`.

## Motion

| Element | Motion | Duration · curve |
|---|---|---|
| Opening a chat (phone) | slides in from the right, list moves back 24 % | 360 ms in · 240 ms out |
| New message bubble | rises 8 px and fades in, from its own side | 300 ms |
| ✓ → ✓✓ | small rotate + scale in | 260 ms |
| Bottom sheet | slides up / down | 400 ms in · 240 ms out |
| Buttons | shrink to 0.97 while pressed | 140 ms |

- One curve family: `cubic-bezier(0.22, 1, 0.36, 1)` (strong ease-out) and an iOS-like drawer curve for sheets.
- Only `transform` and `opacity` animate. Exits are faster than entries.
- Hover effects only on devices with a real mouse; phones get press feedback instead.
- `prefers-reduced-motion`: every movement becomes a short fade. `prefers-reduced-transparency`: blurred bars become solid.

## States

Every screen has: hover · pressed · focus ring (teal) · loading (skeleton rows shaped like the real list, a bar inside the login button) · empty (logo + one helpful sentence) · error (inline red text, never a pop-up).
