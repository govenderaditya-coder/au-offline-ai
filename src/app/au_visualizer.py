#!/usr/bin/env python3
"""
AU Data Visualization Engine (Pure HTML5 / Inline SVG)
Generates self-contained, dark-mode, animated HTML5/SVG charts, infographics,
CSV visualizations, and grouped comparison charts using only Python stdlib.
"""


class AUVisualizer:
    """Data visualization and concept infographic engine using pure HTML5 and inline SVG."""

    PALETTE = [
        "#FF6384",
        "#36A2EB",
        "#FFCE56",
        "#4BC0C0",
        "#9966FF",
        "#FF9F40",
        "#C9CBCF",
    ]

    def __init__(self, output_dir: str = "", db_path: str = ""):
        """Initialize output directory and SQLite persistence database."""
        import os

        self.output_dir = output_dir or os.path.expanduser("~/Documents/AU_Notes/Visuals")
        self.db_dir = os.path.expanduser("~/.offline-ai")
        self.db_path = db_path or os.path.join(self.db_dir, "visualizer.db")

        os.makedirs(self.output_dir, exist_ok=True)
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._init_db()

    def _query_brain(self, prompt, model="au-assistant:latest"):
        """Query local Ollama model with graceful fallback when unavailable."""
        import urllib.request, json
        try:
            data = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode()
            req = urllib.request.Request(
                "http://localhost:11434/api/generate",
                data=data,
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=120) as resp:
                return json.loads(resp.read().decode()).get("response", "")
        except:
            return "Brain unavailable"

    def _get_conn(self):
        """Return a configured SQLite connection."""
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        """Create visualization history table if it does not exist."""
        with self._get_conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS visualizations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    title TEXT NOT NULL,
                    chart_type TEXT NOT NULL,
                    html_path TEXT NOT NULL,
                    metadata_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _record_visual(self, kind: str, title: str, chart_type: str, html_path: str, metadata: dict):
        """Persist generated visualization metadata to SQLite."""
        import json
        from datetime import datetime

        try:
            with self._get_conn() as conn:
                conn.execute(
                    """
                    INSERT INTO visualizations (kind, title, chart_type, html_path, metadata_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        kind,
                        title,
                        chart_type,
                        html_path,
                        json.dumps(metadata, default=str),
                        datetime.now().isoformat(),
                    ),
                )
                conn.commit()
        except Exception:
            pass

    def get_history(self, limit: int = 20) -> list:
        """Return recent visualizations stored in SQLite."""
        import json

        try:
            with self._get_conn() as conn:
                rows = conn.execute(
                    "SELECT id, kind, title, chart_type, html_path, metadata_json, created_at "
                    "FROM visualizations ORDER BY id DESC LIMIT ?",
                    (int(limit),),
                ).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                try:
                    item["metadata"] = json.loads(item.pop("metadata_json"))
                except Exception:
                    item["metadata"] = {}
                results.append(item)
            return results
        except Exception:
            return []

    def _sanitize_filename(self, text: str, max_len: int = 40) -> str:
        """Sanitize arbitrary text into a safe filename component."""
        import re

        cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", (text or "Visual").strip()).strip("_")
        return (cleaned[:max_len] or "Visual").strip("_") or "Visual"

    def _unique_html_path(self, prefix: str, name: str) -> str:
        """Generate a unique HTML output path inside ~/Documents/AU_Notes/Visuals/."""
        import os
        from datetime import datetime

        os.makedirs(self.output_dir, exist_ok=True)
        safe = self._sanitize_filename(name)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        candidate = os.path.join(self.output_dir, f"{prefix}_{safe}_{timestamp}.html")
        counter = 1
        while os.path.exists(candidate):
            candidate = os.path.join(self.output_dir, f"{prefix}_{safe}_{timestamp}_{counter}.html")
            counter += 1
        return candidate

    def _to_float(self, value):
        """Attempt to coerce a value (including formatted numbers) to float."""
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            import math

            return None if (math.isnan(value) or math.isinf(value)) else float(value)
        if value is None:
            return None
        s = str(value).strip()
        if not s:
            return None
        s = s.replace(",", "").replace("$", "").replace("€", "").replace("£", "")
        if s.endswith("%"):
            s = s[:-1].strip()
        try:
            import math

            num = float(s)
            return None if (math.isnan(num) or math.isinf(num)) else num
        except ValueError:
            return None

    def _nice_bounds(self, vmin: float, vmax: float, include_zero: bool = True, ticks: int = 5):
        """Compute clean axis bounds and tick intervals."""
        import math

        if include_zero:
            vmin = min(0.0, vmin)
            vmax = max(0.0, vmax)

        if vmin == vmax:
            pad = abs(vmin) * 0.2 if vmin != 0 else 1.0
            vmin = 0.0 if include_zero and vmin >= 0 else vmin - pad
            vmax = vmax + pad

        span = vmax - vmin
        raw_step = span / max(1, ticks)
        mag = 10 ** math.floor(math.log10(raw_step))
        norm = raw_step / mag
        if norm <= 1.0:
            nice_norm = 1.0
        elif norm <= 2.0:
            nice_norm = 2.0
        elif norm <= 2.5:
            nice_norm = 2.5
        elif norm <= 5.0:
            nice_norm = 5.0
        else:
            nice_norm = 10.0
        step = nice_norm * mag

        nice_min = math.floor(vmin / step) * step
        nice_max = math.ceil(vmax / step) * step
        if include_zero and vmin >= 0:
            nice_min = 0.0

        tick_values = []
        cur = nice_min
        limit = 0
        while cur <= nice_max + step * 1e-9 and limit < 20:
            tick_values.append(0.0 if abs(cur) < step * 1e-9 else cur)
            cur += step
            limit += 1

        return nice_min, nice_max, tick_values

    def _format_num(self, val: float) -> str:
        """Format numbers concisely for axis ticks and data labels."""
        if abs(val) >= 1_000_000:
            return f"{val / 1_000_000:.2f}M".rstrip("0").rstrip(".")
        if abs(val) >= 10_000:
            return f"{val / 1_000:.1f}K".rstrip("0").rstrip(".")
        if abs(val - round(val)) < 1e-6:
            return str(int(round(val)))
        return f"{val:.2f}".rstrip("0").rstrip(".")

    def _normalize_series(self, data: dict):
        """Normalize single-series or multi-dataset dictionary into (labels, datasets, x_values)."""
        if not isinstance(data, dict):
            raise ValueError("data must be a dictionary")

        raw_labels = data.get("labels")
        datasets_out = []

        if "datasets" in data and isinstance(data["datasets"], list) and data["datasets"]:
            max_len = 0
            for idx, ds in enumerate(data["datasets"]):
                if not isinstance(ds, dict):
                    continue
                ds_label = str(ds.get("label", f"Series {idx + 1}"))
                vals_raw = ds.get("values", ds.get("data", []))
                points = []
                parsed_vals = []
                for p_idx, item in enumerate(vals_raw):
                    if isinstance(item, dict) and ("x" in item and "y" in item):
                        xv = self._to_float(item["x"])
                        yv = self._to_float(item["y"])
                        if xv is not None and yv is not None:
                            points.append((xv, yv))
                            parsed_vals.append(yv)
                    elif isinstance(item, (list, tuple)) and len(item) >= 2:
                        xv = self._to_float(item[0])
                        yv = self._to_float(item[1])
                        if xv is not None and yv is not None:
                            points.append((xv, yv))
                            parsed_vals.append(yv)
                    else:
                        yv = self._to_float(item)
                        if yv is not None:
                            parsed_vals.append(yv)
                            points.append((float(p_idx + 1), yv))
                max_len = max(max_len, len(parsed_vals))
                datasets_out.append({
                    "label": ds_label,
                    "values": parsed_vals,
                    "points": points,
                    "color": self.PALETTE[idx % len(self.PALETTE)],
                })
            if raw_labels is None:
                labels = [str(i + 1) for i in range(max_len)]
            else:
                labels = [str(lbl) for lbl in raw_labels]
            x_values = [self._to_float(lbl) for lbl in labels]
            return labels, datasets_out, x_values

        if "x" in data and "y" in data:
            xs = list(data.get("x") or [])
            ys = list(data.get("y") or [])
            n = min(len(xs), len(ys))
            labels = [str(xs[i]) for i in range(n)]
            points = []
            vals = []
            for i in range(n):
                xv = self._to_float(xs[i])
                yv = self._to_float(ys[i])
                if yv is not None:
                    vals.append(yv)
                    points.append((xv if xv is not None else float(i + 1), yv))
            datasets_out.append({
                "label": str(data.get("label", "Value")),
                "values": vals,
                "points": points,
                "color": self.PALETTE[0],
            })
            x_values = [self._to_float(lbl) for lbl in labels]
            return labels, datasets_out, x_values

        if "points" in data and isinstance(data["points"], list):
            points = []
            vals = []
            labels = []
            for i, pt in enumerate(data["points"]):
                if isinstance(pt, dict) and "x" in pt and "y" in pt:
                    xv = self._to_float(pt["x"])
                    yv = self._to_float(pt["y"])
                elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
                    xv = self._to_float(pt[0])
                    yv = self._to_float(pt[1])
                else:
                    continue
                if xv is not None and yv is not None:
                    points.append((xv, yv))
                    vals.append(yv)
                    labels.append(self._format_num(xv))
            datasets_out.append({
                "label": str(data.get("label", "Points")),
                "values": vals,
                "points": points,
                "color": self.PALETTE[0],
            })
            x_values = [p[0] for p in points]
            return labels, datasets_out, x_values

        raw_values = data.get("values", [])
        vals = []
        clean_labels = []
        points = []
        for idx, val in enumerate(raw_values):
            num = self._to_float(val)
            if num is None:
                continue
            vals.append(num)
            lbl = str(raw_labels[idx]) if raw_labels and idx < len(raw_labels) else str(idx + 1)
            clean_labels.append(lbl)
            x_num = self._to_float(lbl)
            points.append((x_num if x_num is not None else float(idx + 1), num))

        datasets_out.append({
            "label": str(data.get("label", "Series 1")),
            "values": vals,
            "points": points,
            "color": self.PALETTE[0],
        })
        x_values = [self._to_float(lbl) for lbl in clean_labels]
        return clean_labels, datasets_out, x_values

    def _build_bar_svg(self, labels: list, datasets: list, title: str, x_title: str = "", y_title: str = "") -> str:
        """Render grouped or single-series vertical bar chart SVG."""
        import html

        w, h = 880, 480
        pad_l, pad_r, pad_t, pad_b = 76, 32, 46, 86
        plot_w = w - pad_l - pad_r
        plot_h = h - pad_t - pad_b

        all_vals = [v for ds in datasets for v in ds["values"]]
        if not all_vals or not labels:
            return self._empty_svg("No numeric bar data available")

        ymin, ymax, yticks = self._nice_bounds(min(all_vals), max(all_vals), include_zero=True)
        yspan = ymax - ymin if ymax != ymin else 1.0

        def y_px(val: float) -> float:
            return pad_t + plot_h - ((val - ymin) / yspan) * plot_h

        zero_y = y_px(0.0)
        parts = [
            f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{html.escape(title)}">',
            '<defs>',
            '  <linearGradient id="bgGrad" x1="0" y1="0" x2="0" y2="1">',
            '    <stop offset="0%" stop-color="#161b22"/>',
            '    <stop offset="100%" stop-color="#0d1117"/>',
            '  </linearGradient>',
            '</defs>',
            f'<rect width="{w}" height="{h}" rx="12" fill="url(#bgGrad)"/>',
        ]

        # Horizontal grid lines & Y-axis ticks
        for tv in yticks:
            yp = y_px(tv)
            is_zero = abs(tv) < 1e-9
            stroke = "#484f58" if is_zero else "#21262d"
            sw = "1.5" if is_zero else "1"
            parts.append(f'<line x1="{pad_l}" y1="{yp:.1f}" x2="{w - pad_r}" y2="{yp:.1f}" stroke="{stroke}" stroke-width="{sw}"/>')
            parts.append(
                f'<text x="{pad_l - 10}" y="{yp + 4:.1f}" text-anchor="end" fill="#8b949e" font-size="12">{html.escape(self._format_num(tv))}</text>'
            )

        # Axes
        parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>')
        parts.append(f'<line x1="{pad_l}" y1="{zero_y:.1f}" x2="{w - pad_r}" y2="{zero_y:.1f}" stroke="#484f58" stroke-width="1.5"/>')

        n_groups = len(labels)
        n_series = len(datasets)
        group_w = plot_w / max(1, n_groups)
        inner_pad = min(14.0, group_w * 0.18)
        avail_w = max(8.0, group_w - inner_pad * 2)
        bar_gap = min(6.0, avail_w * 0.1) if n_series > 1 else 0.0
        bar_w = max(4.0, (avail_w - bar_gap * (n_series - 1)) / max(1, n_series))
        rotate_x = n_groups > 8 or any(len(lbl) > 10 for lbl in labels)

        for g_idx, lbl in enumerate(labels):
            gx = pad_l + g_idx * group_w
            for s_idx, ds in enumerate(datasets):
                if g_idx >= len(ds["values"]):
                    continue
                val = ds["values"][g_idx]
                color = self.PALETTE[g_idx % len(self.PALETTE)] if n_series == 1 else ds["color"]
                bx = gx + inner_pad + s_idx * (bar_w + bar_gap)
                vy = y_px(val)
                top_y = min(vy, zero_y)
                bar_h = max(2.0, abs(zero_y - vy))
                delay = min(0.6, g_idx * 0.04 + s_idx * 0.03)
                tip = f"{ds['label']}: {lbl} = {self._format_num(val)}" if n_series > 1 else f"{lbl}: {self._format_num(val)}"
                parts.append(
                    f'<g class="bar-group">'
                    f'<rect class="anim-bar" x="{bx:.1f}" y="{top_y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="4" '
                    f'fill="{color}" fill-opacity="0.9" style="transform-origin: {bx + bar_w / 2:.1f}px {zero_y:.1f}px; animation-delay: {delay:.2f}s;">'
                    f'<title>{html.escape(tip)}</title></rect>'
                )
                if n_groups * n_series <= 24:
                    lbl_y = top_y - 6 if val >= 0 else top_y + bar_h + 14
                    parts.append(
                        f'<text x="{bx + bar_w / 2:.1f}" y="{lbl_y:.1f}" text-anchor="middle" fill="#c9d1d9" font-size="11" font-weight="600">'
                        f'{html.escape(self._format_num(val))}</text>'
                    )
                parts.append("</g>")

            cx = gx + group_w / 2
            short_lbl = lbl if len(lbl) <= 16 else lbl[:14] + ".."
            if rotate_x:
                parts.append(
                    f'<text x="{cx:.1f}" y="{pad_t + plot_h + 18}" text-anchor="end" fill="#8b949e" font-size="11" '
                    f'transform="rotate(-32 {cx:.1f} {pad_t + plot_h + 18})"><title>{html.escape(lbl)}</title>{html.escape(short_lbl)}</text>'
                )
            else:
                parts.append(
                    f'<text x="{cx:.1f}" y="{pad_t + plot_h + 22}" text-anchor="middle" fill="#8b949e" font-size="12">'
                    f'<title>{html.escape(lbl)}</title>{html.escape(short_lbl)}</text>'
                )

        if y_title:
            parts.append(
                f'<text x="18" y="{pad_t + plot_h / 2:.1f}" text-anchor="middle" fill="#8b949e" font-size="12" '
                f'transform="rotate(-90 18 {pad_t + plot_h / 2:.1f})">{html.escape(y_title)}</text>'
            )
        if x_title:
            parts.append(
                f'<text x="{pad_l + plot_w / 2:.1f}" y="{h - 10}" text-anchor="middle" fill="#8b949e" font-size="12">{html.escape(x_title)}</text>'
            )

        parts.append("</svg>")
        return "\n".join(parts)

    def _build_line_svg(self, labels: list, datasets: list, title: str, x_title: str = "", y_title: str = "") -> str:
        """Render single or multi-series animated line chart SVG."""
        import html

        w, h = 880, 480
        pad_l, pad_r, pad_t, pad_b = 76, 36, 46, 86
        plot_w = w - pad_l - pad_r
        plot_h = h - pad_t - pad_b

        all_vals = [v for ds in datasets for v in ds["values"]]
        if not all_vals or not labels:
            return self._empty_svg("No numeric line data available")

        ymin, ymax, yticks = self._nice_bounds(min(all_vals), max(all_vals), include_zero=False)
        yspan = ymax - ymin if ymax != ymin else 1.0

        def y_px(val: float) -> float:
            return pad_t + plot_h - ((val - ymin) / yspan) * plot_h

        n_pts = len(labels)
        x_step = plot_w / max(1, n_pts - 1) if n_pts > 1 else 0.0

        def x_px(idx: int) -> float:
            return pad_l + plot_w / 2 if n_pts == 1 else pad_l + idx * x_step

        parts = [
            f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{html.escape(title)}">',
            f'<rect width="{w}" height="{h}" rx="12" fill="#0d1117"/>',
        ]

        for tv in yticks:
            yp = y_px(tv)
            parts.append(f'<line x1="{pad_l}" y1="{yp:.1f}" x2="{w - pad_r}" y2="{yp:.1f}" stroke="#21262d" stroke-width="1"/>')
            parts.append(
                f'<text x="{pad_l - 10}" y="{yp + 4:.1f}" text-anchor="end" fill="#8b949e" font-size="12">{html.escape(self._format_num(tv))}</text>'
            )

        parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>')
        parts.append(f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>')

        rotate_x = n_pts > 8 or any(len(lbl) > 10 for lbl in labels)
        label_stride = max(1, n_pts // 12)
        for idx, lbl in enumerate(labels):
            xp = x_px(idx)
            if idx % label_stride == 0 or idx == n_pts - 1:
                parts.append(f'<line x1="{xp:.1f}" y1="{pad_t}" x2="{xp:.1f}" y2="{pad_t + plot_h}" stroke="#1b2028" stroke-width="1"/>')
                short_lbl = lbl if len(lbl) <= 15 else lbl[:13] + ".."
                if rotate_x:
                    parts.append(
                        f'<text x="{xp:.1f}" y="{pad_t + plot_h + 18}" text-anchor="end" fill="#8b949e" font-size="11" '
                        f'transform="rotate(-32 {xp:.1f} {pad_t + plot_h + 18})"><title>{html.escape(lbl)}</title>{html.escape(short_lbl)}</text>'
                    )
                else:
                    parts.append(
                        f'<text x="{xp:.1f}" y="{pad_t + plot_h + 22}" text-anchor="middle" fill="#8b949e" font-size="12">'
                        f'<title>{html.escape(lbl)}</title>{html.escape(short_lbl)}</text>'
                    )

        for s_idx, ds in enumerate(datasets):
            vals = ds["values"]
            if not vals:
                continue
            color = ds["color"]
            coords = [(x_px(i), y_px(v)) for i, v in enumerate(vals) if i < n_pts]
            if len(coords) >= 2:
                pts_str = " ".join(f"{cx:.1f},{cy:.1f}" for cx, cy in coords)
                if len(datasets) == 1:
                    area_pts = f"{coords[0][0]:.1f},{pad_t + plot_h:.1f} {pts_str} {coords[-1][0]:.1f},{pad_t + plot_h:.1f}"
                    parts.append(f'<polygon points="{area_pts}" fill="{color}" fill-opacity="0.12"/>')
                parts.append(
                    f'<polyline class="anim-line" points="{pts_str}" fill="none" stroke="{color}" stroke-width="3" '
                    f'stroke-linecap="round" stroke-linejoin="round" style="animation-delay: {s_idx * 0.12:.2f}s;"/>'
                )
            for i, (cx, cy) in enumerate(coords):
                lbl = labels[i] if i < len(labels) else str(i + 1)
                tip = f"{ds['label']} | {lbl}: {self._format_num(vals[i])}"
                parts.append(
                    f'<circle class="anim-dot" cx="{cx:.1f}" cy="{cy:.1f}" r="5" fill="#0d1117" stroke="{color}" stroke-width="2.5">'
                    f'<title>{html.escape(tip)}</title></circle>'
                )

        if y_title:
            parts.append(
                f'<text x="18" y="{pad_t + plot_h / 2:.1f}" text-anchor="middle" fill="#8b949e" font-size="12" '
                f'transform="rotate(-90 18 {pad_t + plot_h / 2:.1f})">{html.escape(y_title)}</text>'
            )
        if x_title:
            parts.append(
                f'<text x="{pad_l + plot_w / 2:.1f}" y="{h - 10}" text-anchor="middle" fill="#8b949e" font-size="12">{html.escape(x_title)}</text>'
            )

        parts.append("</svg>")
        return "\n".join(parts)

    def _build_pie_svg(self, labels: list, datasets: list, title: str) -> str:
        """Render animated donut/pie chart SVG with percentage labels and legend."""
        import html
        import math

        w, h = 880, 480
        vals = datasets[0]["values"] if datasets else []
        slices = []
        for idx, val in enumerate(vals):
            if val > 0:
                lbl = labels[idx] if idx < len(labels) else f"Slice {idx + 1}"
                slices.append((lbl, val, self.PALETTE[idx % len(self.PALETTE)]))

        if not slices:
            return self._empty_svg("Pie chart requires at least one positive value")

        total = sum(v for _, v, _ in slices)
        cx, cy = 270.0, 240.0
        r = 165.0

        parts = [
            f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{html.escape(title)}">',
            f'<rect width="{w}" height="{h}" rx="12" fill="#0d1117"/>',
        ]

        if len(slices) == 1:
            lbl, val, color = slices[0]
            parts.append(
                f'<circle class="anim-pie" cx="{cx}" cy="{cy}" r="{r}" fill="{color}" stroke="#0d1117" stroke-width="2">'
                f'<title>{html.escape(lbl)}: {self._format_num(val)} (100%)</title></circle>'
            )
            parts.append(
                f'<text x="{cx}" y="{cy + 5}" text-anchor="middle" fill="#ffffff" font-size="16" font-weight="700">100%</text>'
            )
        else:
            angle = -math.pi / 2
            for idx, (lbl, val, color) in enumerate(slices):
                frac = val / total
                sweep = frac * 2 * math.pi
                end_angle = angle + sweep
                x1 = cx + r * math.cos(angle)
                y1 = cy + r * math.sin(angle)
                x2 = cx + r * math.cos(end_angle)
                y2 = cy + r * math.sin(end_angle)
                large_arc = 1 if sweep > math.pi else 0
                d = f"M {cx:.2f} {cy:.2f} L {x1:.2f} {y1:.2f} A {r:.2f} {r:.2f} 0 {large_arc} 1 {x2:.2f} {y2:.2f} Z"
                pct = frac * 100
                parts.append(
                    f'<path class="anim-pie" d="{d}" fill="{color}" stroke="#0d1117" stroke-width="2.5" '
                    f'style="transform-origin: {cx}px {cy}px; animation-delay: {idx * 0.05:.2f}s;">'
                    f'<title>{html.escape(lbl)}: {self._format_num(val)} ({pct:.1f}%)</title></path>'
                )
                if pct >= 5.0:
                    mid = angle + sweep / 2
                    tx = cx + (r * 0.65) * math.cos(mid)
                    ty = cy + (r * 0.65) * math.sin(mid)
                    parts.append(
                        f'<text x="{tx:.1f}" y="{ty + 4:.1f}" text-anchor="middle" fill="#0d1117" font-size="12" font-weight="700">{pct:.1f}%</text>'
                    )
                angle = end_angle

        # Right-side Legend inside SVG
        lx, ly = 500, 70
        parts.append(f'<text x="{lx}" y="{ly - 16}" fill="#e6edf3" font-size="14" font-weight="700">Distribution Breakdown</text>')
        for idx, (lbl, val, color) in enumerate(slices[:14]):
            row_y = ly + idx * 27
            pct = (val / total) * 100
            short_lbl = lbl if len(lbl) <= 22 else lbl[:20] + ".."
            parts.append(f'<rect x="{lx}" y="{row_y}" width="14" height="14" rx="3" fill="{color}"/>')
            parts.append(
                f'<text x="{lx + 24}" y="{row_y + 12}" fill="#c9d1d9" font-size="13">'
                f'<title>{html.escape(lbl)}</title>{html.escape(short_lbl)}</text>'
            )
            parts.append(
                f'<text x="{w - 28}" y="{row_y + 12}" text-anchor="end" fill="#8b949e" font-size="13" font-weight="600">'
                f'{self._format_num(val)} ({pct:.1f}%)</text>'
            )

        parts.append("</svg>")
        return "\n".join(parts)

    def _build_scatter_svg(self, labels: list, datasets: list, title: str, x_title: str = "", y_title: str = "") -> str:
        """Render 2D scatter plot SVG with numeric X and Y axes."""
        import html

        w, h = 880, 480
        pad_l, pad_r, pad_t, pad_b = 76, 36, 46, 72
        plot_w = w - pad_l - pad_r
        plot_h = h - pad_t - pad_b

        all_pts = [pt for ds in datasets for pt in ds.get("points", [])]
        if not all_pts:
            return self._empty_svg("No numeric scatter points available")

        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        xmin, xmax, xticks = self._nice_bounds(min(xs), max(xs), include_zero=False)
        ymin, ymax, yticks = self._nice_bounds(min(ys), max(ys), include_zero=False)
        xspan = xmax - xmin if xmax != xmin else 1.0
        yspan = ymax - ymin if ymax != ymin else 1.0

        def x_px(xv: float) -> float:
            return pad_l + ((xv - xmin) / xspan) * plot_w

        def y_px(yv: float) -> float:
            return pad_t + plot_h - ((yv - ymin) / yspan) * plot_h

        parts = [
            f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{html.escape(title)}">',
            f'<rect width="{w}" height="{h}" rx="12" fill="#0d1117"/>',
        ]

        for tv in yticks:
            yp = y_px(tv)
            parts.append(f'<line x1="{pad_l}" y1="{yp:.1f}" x2="{w - pad_r}" y2="{yp:.1f}" stroke="#21262d" stroke-width="1"/>')
            parts.append(f'<text x="{pad_l - 10}" y="{yp + 4:.1f}" text-anchor="end" fill="#8b949e" font-size="12">{html.escape(self._format_num(tv))}</text>')

        for tv in xticks:
            xp = x_px(tv)
            parts.append(f'<line x1="{xp:.1f}" y1="{pad_t}" x2="{xp:.1f}" y2="{pad_t + plot_h}" stroke="#21262d" stroke-width="1"/>')
            parts.append(f'<text x="{xp:.1f}" y="{pad_t + plot_h + 20}" text-anchor="middle" fill="#8b949e" font-size="12">{html.escape(self._format_num(tv))}</text>')

        parts.append(f'<line x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{pad_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>')
        parts.append(f'<line x1="{pad_l}" y1="{pad_t + plot_h}" x2="{w - pad_r}" y2="{pad_t + plot_h}" stroke="#30363d" stroke-width="1.5"/>')

        for s_idx, ds in enumerate(datasets):
            color = ds["color"]
            for p_idx, (xv, yv) in enumerate(ds.get("points", [])):
                cx, cy = x_px(xv), y_px(yv)
                delay = min(0.5, p_idx * 0.015)
                tip = f"{ds['label']} ({self._format_num(xv)}, {self._format_num(yv)})"
                parts.append(
                    f'<circle class="anim-dot" cx="{cx:.1f}" cy="{cy:.1f}" r="6" fill="{color}" fill-opacity="0.82" '
                    f'stroke="#e6edf3" stroke-width="1" style="animation-delay: {delay:.2f}s;">'
                    f'<title>{html.escape(tip)}</title></circle>'
                )

        if y_title:
            parts.append(
                f'<text x="18" y="{pad_t + plot_h / 2:.1f}" text-anchor="middle" fill="#8b949e" font-size="12" '
                f'transform="rotate(-90 18 {pad_t + plot_h / 2:.1f})">{html.escape(y_title)}</text>'
            )
        if x_title:
            parts.append(
                f'<text x="{pad_l + plot_w / 2:.1f}" y="{h - 10}" text-anchor="middle" fill="#8b949e" font-size="12">{html.escape(x_title)}</text>'
            )

        parts.append("</svg>")
        return "\n".join(parts)

    def _build_histogram_svg(self, labels: list, datasets: list, title: str, x_title: str = "") -> str:
        """Compute histogram bins from numeric values and render frequency bar SVG."""
        import math

        raw_vals = datasets[0]["values"] if datasets else []
        if not raw_vals:
            return self._empty_svg("No numeric values for histogram")

        # If caller supplied explicit pre-binned string labels alongside counts, plot directly
        if labels and len(labels) == len(raw_vals) and any(self._to_float(lbl) is None for lbl in labels):
            bin_labels = labels
            bin_counts = raw_vals
        else:
            vmin, vmax = min(raw_vals), max(raw_vals)
            if vmin == vmax:
                bin_labels = [f"{self._format_num(vmin)}"]
                bin_counts = [float(len(raw_vals))]
            else:
                n = len(raw_vals)
                bins = max(5, min(12, int(round(1 + math.log2(max(2, n))))))
                width = (vmax - vmin) / bins
                counts = [0] * bins
                for v in raw_vals:
                    idx = int((v - vmin) / width)
                    if idx >= bins:
                        idx = bins - 1
                    counts[idx] += 1
                bin_labels = [
                    f"{self._format_num(vmin + i * width)}-{self._format_num(vmin + (i + 1) * width)}"
                    for i in range(bins)
                ]
                bin_counts = [float(c) for c in counts]

        hist_ds = [{
            "label": datasets[0].get("label", "Frequency") if datasets else "Frequency",
            "values": bin_counts,
            "color": self.PALETTE[1],
        }]
        return self._build_bar_svg(bin_labels, hist_ds, title, x_title=x_title or "Bins", y_title="Frequency")

    def _empty_svg(self, message: str) -> str:
        """Return a dark-mode placeholder SVG when data is empty."""
        import html

        return (
            '<svg viewBox="0 0 880 300" xmlns="http://www.w3.org/2000/svg">'
            '<rect width="880" height="300" rx="12" fill="#0d1117"/>'
            f'<text x="440" y="155" text-anchor="middle" fill="#8b949e" font-size="16">{html.escape(message)}</text>'
            "</svg>"
        )

    def _wrap_chart_html(self, title: str, chart_type: str, svg_markup: str, datasets: list, stats: dict) -> str:
        """Wrap inline SVG inside a responsive, dark-mode animated HTML5 page."""
        import html
        from datetime import datetime

        safe_title = html.escape(title)
        safe_type = html.escape(chart_type.upper())
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        legend_items = []
        if chart_type != "pie":
            for ds in datasets:
                legend_items.append(
                    f'<span class="legend-chip">'
                    f'<span class="dot" style="background:{ds["color"]};"></span>'
                    f'{html.escape(ds["label"])}</span>'
                )
        legend_html = "".join(legend_items)

        stat_cards = "".join(
            f'<div class="stat-card"><div class="stat-label">{html.escape(k)}</div>'
            f'<div class="stat-val">{html.escape(str(v))}</div></div>'
            for k, v in stats.items()
        )

        return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{safe_title} — AU Visualizer</title>
  <style>
    :root {{
      --bg: #0b0f17;
      --surface: #131924;
      --border: #252f42;
      --text: #e6edf3;
      --muted: #8b949e;
    }}
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: radial-gradient(circle at top right, #172033 0%, var(--bg) 60%);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, sans-serif;
      min-height: 100vh;
      padding: 28px 18px;
      display: flex;
      justify-content: center;
      align-items: flex-start;
    }}
    .container {{
      width: 100%;
      max-width: 980px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 18px;
      padding: 26px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.55);
      animation: fadeSlide 0.45s ease-out both;
    }}
    .header {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      flex-wrap: wrap;
      gap: 12px;
      margin-bottom: 18px;
    }}
    h1 {{ font-size: 24px; font-weight: 700; letter-spacing: -0.3px; }}
    .badge {{
      background: rgba(54, 162, 235, 0.16);
      color: #36A2EB;
      border: 1px solid rgba(54, 162, 235, 0.35);
      padding: 5px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.7px;
    }}
    .legend {{
      display: flex;
      flex-wrap: wrap;
      gap: 10px;
      margin-bottom: 16px;
    }}
    .legend-chip {{
      display: inline-flex;
      align-items: center;
      gap: 7px;
      background: #0d1117;
      border: 1px solid var(--border);
      padding: 5px 11px;
      border-radius: 999px;
      font-size: 13px;
      color: #c9d1d9;
    }}
    .dot {{ width: 10px; height: 10px; border-radius: 50%; display: inline-block; }}
    .chart-wrap {{
      width: 100%;
      overflow: hidden;
      border-radius: 12px;
      border: 1px solid var(--border);
      background: #0d1117;
    }}
    .chart-wrap svg {{ width: 100%; height: auto; display: block; }}
    .stats-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
      gap: 12px;
      margin-top: 18px;
    }}
    .stat-card {{
      background: #0d1117;
      border: 1px solid var(--border);
      border-radius: 10px;
      padding: 12px 14px;
    }}
    .stat-label {{ font-size: 11px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.6px; }}
    .stat-val {{ font-size: 18px; font-weight: 700; margin-top: 4px; color: #f0f6fc; }}
    .footer {{
      margin-top: 18px;
      font-size: 12px;
      color: var(--muted);
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 8px;
    }}
    .anim-bar {{ animation: barGrow 0.65s cubic-bezier(0.22, 1, 0.36, 1) both; transition: fill-opacity 0.2s; }}
    .anim-bar:hover {{ fill-opacity: 1; filter: brightness(1.15); cursor: pointer; }}
    .anim-line {{
      stroke-dasharray: 3000;
      stroke-dashoffset: 3000;
      animation: drawLine 1.1s ease-out forwards;
    }}
    .anim-dot {{ animation: popIn 0.45s ease-out both; transition: r 0.15s; cursor: pointer; }}
    .anim-dot:hover {{ r: 8; }}
    .anim-pie {{ animation: piePop 0.55s ease-out both; transition: transform 0.2s; cursor: pointer; }}
    .anim-pie:hover {{ transform: scale(1.025); }}
    @keyframes fadeSlide {{ from {{ opacity: 0; transform: translateY(10px); }} to {{ opacity: 1; transform: translateY(0); }} }}
    @keyframes barGrow {{ from {{ transform: scaleY(0); opacity: 0.2; }} to {{ transform: scaleY(1); opacity: 1; }} }}
    @keyframes drawLine {{ to {{ stroke-dashoffset: 0; }} }}
    @keyframes popIn {{ from {{ transform: scale(0); opacity: 0; }} to {{ transform: scale(1); opacity: 1; }} }}
    @keyframes piePop {{ from {{ transform: scale(0.85); opacity: 0; }} to {{ transform: scale(1); opacity: 1; }} }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>{safe_title}</h1>
      <span class="badge">{safe_type} CHART</span>
    </div>
    {f'<div class="legend">{legend_html}</div>' if legend_html else ''}
    <div class="chart-wrap">
      {svg_markup}
    </div>
    <div class="stats-grid">{stat_cards}</div>
    <div class="footer">
      <span>AU Offline AI Visualizer (HTML5 / Pure SVG)</span>
      <span>Generated {html.escape(timestamp)}</span>
    </div>
  </div>
</body>
</html>"""

    def visualize_data(self, data: dict, chart_type: str = "bar", title: str = "Chart") -> dict:
        """Generate a self-contained HTML5/SVG chart and persist metadata to SQLite."""
        import statistics

        ctype = (chart_type or "bar").strip().lower()
        supported = {"bar", "line", "pie", "scatter", "histogram"}
        if ctype not in supported:
            return {"success": False, "html_path": "", "chart_type": ctype, "error": f"Unsupported chart_type: {ctype}"}

        try:
            labels, datasets, _ = self._normalize_series(data)
        except Exception as exc:
            return {"success": False, "html_path": "", "chart_type": ctype, "error": str(exc)}

        all_vals = [v for ds in datasets for v in ds["values"]]
        if not all_vals:
            return {"success": False, "html_path": "", "chart_type": ctype, "error": "No numeric values provided"}

        x_title = str(data.get("x_label", "")) if isinstance(data, dict) else ""
        y_title = str(data.get("y_label", "")) if isinstance(data, dict) else ""

        if ctype == "bar":
            svg = self._build_bar_svg(labels, datasets, title, x_title=x_title, y_title=y_title)
        elif ctype == "line":
            svg = self._build_line_svg(labels, datasets, title, x_title=x_title, y_title=y_title)
        elif ctype == "pie":
            svg = self._build_pie_svg(labels, datasets, title)
        elif ctype == "scatter":
            svg = self._build_scatter_svg(labels, datasets, title, x_title=x_title, y_title=y_title)
        else:
            svg = self._build_histogram_svg(labels, datasets, title, x_title=x_title)

        stats = {
            "Data Points": len(all_vals),
            "Min": self._format_num(min(all_vals)),
            "Max": self._format_num(max(all_vals)),
            "Mean": self._format_num(statistics.mean(all_vals)),
        }
        if len(all_vals) > 1:
            stats["Total"] = self._format_num(sum(all_vals))

        html_doc = self._wrap_chart_html(title, ctype, svg, datasets, stats)
        out_path = self._unique_html_path("Chart", title)
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(html_doc)

        self._record_visual("chart", title, ctype, out_path, {"series": len(datasets), "points": len(all_vals)})
        return {"success": True, "html_path": out_path, "chart_type": ctype}

    def _parse_concept_sections(self, concept: str, raw_text: str) -> dict:
        """Parse brain output or construct structured sections for the concept infographic."""
        import json
        import re

        if raw_text and raw_text != "Brain unavailable":
            cleaned = re.sub(r"```(?:json)?|```", "", raw_text).strip()
            try:
                parsed = json.loads(cleaned)
                if isinstance(parsed, dict) and parsed.get("nodes"):
                    return parsed
            except Exception:
                pass

            lines = [ln.strip("-*• \t") for ln in raw_text.splitlines() if ln.strip()]
            summary = lines[0] if lines else f"Visual breakdown of {concept}."
            nodes = []
            for idx, ln in enumerate(lines[1:6]):
                parts = ln.split(":", 1)
                heading = parts[0].strip()[:36] or f"Pillar {idx + 1}"
                detail = parts[1].strip() if len(parts) > 1 else ln
                nodes.append({"title": heading, "detail": detail})
            if not nodes:
                nodes = [
                    {"title": "Core Intuition", "detail": summary},
                    {"title": "Mechanism", "detail": f"How {concept} operates step by step."},
                    {"title": "Key Invariant", "detail": "Fundamental rule that governs behavior."},
                    {"title": "Application", "detail": f"Practical real-world use of {concept}."},
                ]
            return {
                "summary": summary,
                "nodes": nodes[:5],
                "takeaways": lines[1:4] if len(lines) > 1 else [summary],
            }

        return {
            "summary": f"{concept} organized into core intuition, working mechanics, and practical application.",
            "nodes": [
                {"title": "1. Core Intuition", "detail": f"High-level mental model and purpose of {concept}."},
                {"title": "2. Inputs & State", "detail": "Foundational building blocks and preconditions."},
                {"title": "3. Core Mechanism", "detail": "Primary transformation or interaction loop."},
                {"title": "4. Key Outputs", "detail": "Observable results, invariants, and edge cases."},
            ],
            "takeaways": [
                f"Understand the fundamental problem {concept} solves.",
                "Trace inputs through the core mechanism step by step.",
                "Watch boundary conditions and common pitfalls.",
            ],
        }

    def visualize_concept(self, concept: str, explanation: str = "") -> dict:
        """Generate an animated HTML5 + inline SVG infographic for a concept."""
        import html
        from datetime import datetime

        if not concept or not str(concept).strip():
            return {"success": False, "html_path": "", "error": "concept is required"}

        concept_str = str(concept).strip()
        text = explanation.strip() if explanation else ""
        if not text:
            prompt = (
                f'Explain "{concept_str}" visually as strict JSON only with keys: '
                '"summary" (1-2 sentences), '
                '"nodes" (list of 4 objects each with "title" and "detail"), '
                'and "takeaways" (list of 3 short strings).'
            )
            text = self._query_brain(prompt)

        structured = self._parse_concept_sections(concept_str, text)
        summary = str(structured.get("summary", ""))
        nodes = structured.get("nodes", [])[:5]
        takeaways = structured.get("takeaways", [])[:4]

        # Build inline SVG architecture / concept-map diagram
        w, h = 880, 340
        cx, cy = 440, 74
        count = max(1, len(nodes))
        svg_parts = [
            f'<svg viewBox="0 0 {w} {h}" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{html.escape(concept_str)} Diagram">',
            '<defs>',
            '  <marker id="arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
            '    <path d="M 0 1 L 10 5 L 0 9 z" fill="#4BC0C0"/>',
            '  </marker>',
            '</defs>',
            f'<rect width="{w}" height="{h}" rx="12" fill="#0d1117"/>',
            f'<rect x="{cx - 170}" y="{cy - 34}" width="340" height="68" rx="14" fill="#162238" stroke="#36A2EB" stroke-width="2.5"/>',
            f'<text x="{cx}" y="{cy + 6}" text-anchor="middle" fill="#f0f6fc" font-size="17" font-weight="700">'
            f'{html.escape(concept_str[:34])}</text>',
        ]

        card_w = min(190, int((w - 60) / count) - 16)
        total_row_w = count * card_w + (count - 1) * 18
        start_x = (w - total_row_w) / 2
        node_y = 200

        for idx, node in enumerate(nodes):
            color = self.PALETTE[idx % len(self.PALETTE)]
            nx = start_x + idx * (card_w + 18)
            ncx = nx + card_w / 2
            svg_parts.append(
                f'<path class="flow-edge" d="M {cx} {cy + 34} C {cx} 145, {ncx:.1f} 140, {ncx:.1f} {node_y - 4}" '
                f'fill="none" stroke="{color}" stroke-width="2" stroke-opacity="0.75" marker-end="url(#arrow)" '
                f'style="animation-delay: {idx * 0.1:.2f}s;"/>'
            )
            if idx < count - 1:
                next_x = start_x + (idx + 1) * (card_w + 18)
                svg_parts.append(
                    f'<line x1="{nx + card_w + 2:.1f}" y1="{node_y + 48}" x2="{next_x - 4:.1f}" y2="{node_y + 48}" '
                    f'stroke="#484f58" stroke-width="2" stroke-dasharray="4 3"/>'
                )

            node_title = str(node.get("title", f"Step {idx + 1}"))
            short_t = node_title if len(node_title) <= 20 else node_title[:18] + ".."
            node_detail = str(node.get("detail", ""))
            short_d = node_detail if len(node_detail) <= 26 else node_detail[:24] + ".."
            svg_parts.append(
                f'<g class="node-card" style="animation-delay: {idx * 0.08:.2f}s;">'
                f'<rect x="{nx:.1f}" y="{node_y}" width="{card_w}" height="96" rx="10" fill="#161b22" stroke="{color}" stroke-width="2">'
                f'<title>{html.escape(node_title + ": " + node_detail)}</title></rect>'
                f'<circle cx="{nx + 20:.1f}" cy="{node_y + 22}" r="10" fill="{color}"/>'
                f'<text x="{nx + 20:.1f}" y="{node_y + 26}" text-anchor="middle" fill="#0d1117" font-size="11" font-weight="700">{idx + 1}</text>'
                f'<text x="{nx + 36:.1f}" y="{node_y + 26}" fill="#f0f6fc" font-size="12.5" font-weight="700">{html.escape(short_t)}</text>'
                f'<text x="{nx + 12:.1f}" y="{node_y + 56}" fill="#8b949e" font-size="11">{html.escape(short_d)}</text>'
                f'</g>'
            )

        svg_parts.append("</svg>")
        svg_diagram = "\n".join(svg_parts)

        pillars_html = "".join(
            f'<div class="pillar" style="border-top: 3px solid {self.PALETTE[i % len(self.PALETTE)]}; animation-delay: {i * 0.08:.2f}s;">'
            f'<div class="pillar-num" style="color:{self.PALETTE[i % len(self.PALETTE)]};">0{i + 1}</div>'
            f'<h3>{html.escape(str(n.get("title", "")))}</h3>'
            f'<p>{html.escape(str(n.get("detail", "")))}</p>'
            f'</div>'
            for i, n in enumerate(nodes)
        )

        takeaways_html = "".join(f"<li>{html.escape(str(t))}</li>" for t in takeaways)
        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(concept_str)} — AU Concept Infographic</title>
  <style>
    * {{ box-sizing: border-box; margin: 0; padding: 0; }}
    body {{
      background: radial-gradient(circle at top left, #171e30 0%, #0b0f17 65%);
      color: #e6edf3;
      font-family: -apple-system, BlinkMacSystemFont, "SF Pro Display", "Segoe UI", Roboto, sans-serif;
      padding: 30px 18px;
      display: flex;
      justify-content: center;
    }}
    .wrap {{
      width: 100%;
      max-width: 980px;
      background: #131924;
      border: 1px solid #252f42;
      border-radius: 18px;
      padding: 28px;
      box-shadow: 0 22px 55px rgba(0,0,0,0.55);
    }}
    .eyebrow {{
      display: inline-block;
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 1px;
      text-transform: uppercase;
      color: #4BC0C0;
      background: rgba(75, 192, 192, 0.14);
      border: 1px solid rgba(75, 192, 192, 0.35);
      padding: 5px 12px;
      border-radius: 999px;
      margin-bottom: 12px;
    }}
    h1 {{ font-size: 28px; font-weight: 800; margin-bottom: 10px; }}
    .summary {{ color: #c9d1d9; font-size: 15.5px; line-height: 1.6; margin-bottom: 22px; }}
    .diagram-box {{
      border: 1px solid #252f42;
      border-radius: 12px;
      overflow: hidden;
      background: #0d1117;
      margin-bottom: 22px;
    }}
    .diagram-box svg {{ width: 100%; height: auto; display: block; }}
    .pillars {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 14px;
      margin-bottom: 22px;
    }}
    .pillar {{
      background: #0d1117;
      border: 1px solid #252f42;
      border-radius: 12px;
      padding: 16px;
      animation: riseIn 0.5s ease-out both;
    }}
    .pillar-num {{ font-size: 12px; font-weight: 800; margin-bottom: 6px; }}
    .pillar h3 {{ font-size: 16px; margin-bottom: 8px; color: #f0f6fc; }}
    .pillar p {{ font-size: 13.5px; color: #8b949e; line-height: 1.5; }}
    .takeaways {{
      background: #0d1117;
      border: 1px solid #252f42;
      border-radius: 12px;
      padding: 18px 22px;
    }}
    .takeaways h2 {{ font-size: 15px; color: #FFCE56; margin-bottom: 10px; text-transform: uppercase; letter-spacing: 0.6px; }}
    .takeaways ul {{ padding-left: 18px; color: #c9d1d9; line-height: 1.7; font-size: 14px; }}
    .footer {{ margin-top: 18px; font-size: 12px; color: #8b949e; display: flex; justify-content: space-between; }}
    .flow-edge {{ stroke-dasharray: 400; stroke-dashoffset: 400; animation: drawEdge 0.8s ease-out forwards; }}
    .node-card {{ animation: riseIn 0.5s ease-out both; }}
    @keyframes drawEdge {{ to {{ stroke-dashoffset: 0; }} }}
    @keyframes riseIn {{ from {{ opacity: 0; transform: translateY(8px); }} to {{ opacity: 1; transform: translateY(0); }} }}
  </style>
</head>
<body>
  <div class="wrap">
    <span class="eyebrow">AU Visual Concept Map</span>
    <h1>{html.escape(concept_str)}</h1>
    <p class="summary">{html.escape(summary)}</p>
    <div class="diagram-box">{svg_diagram}</div>
    <div class="pillars">{pillars_html}</div>
    <div class="takeaways">
      <h2>Key Takeaways</h2>
      <ul>{takeaways_html}</ul>
    </div>
    <div class="footer">
      <span>AU Offline AI Concept Studio</span>
      <span>Generated {html.escape(timestamp)}</span>
    </div>
  </div>
</body>
</html>"""

        out_path = self._unique_html_path("Concept", concept_str)
        with open(out_path, "w", encoding="utf-8") as fh:
            fh.write(html_doc)

        self._record_visual("concept", concept_str, "infographic", out_path, {"nodes": len(nodes)})
        return {"success": True, "html_path": out_path}

    def csv_to_chart(self, csv_path: str, chart_type: str = "bar", x_col: str = "", y_col: str = "") -> dict:
        """Read a CSV file, auto-detect X and Y columns if omitted, and generate an HTML5/SVG chart."""
        import csv
        import os

        expanded = os.path.expanduser(csv_path)
        if not os.path.isfile(expanded):
            return {"success": False, "html_path": "", "error": f"CSV file not found: {expanded}"}

        with open(expanded, "r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            headers = list(reader.fieldnames or [])
            rows = [r for r in reader if any((v or "").strip() for v in r.values())]

        if not headers or not rows:
            return {"success": False, "html_path": "", "error": "CSV file is empty or missing headers"}

        # Classify columns as numeric or categorical
        numeric_cols = []
        categorical_cols = []
        for col in headers:
            non_empty = [r.get(col, "") for r in rows if (r.get(col, "") or "").strip() != ""]
            parsed = [self._to_float(v) for v in non_empty]
            if non_empty and sum(p is not None for p in parsed) / len(non_empty) >= 0.8:
                numeric_cols.append(col)
            else:
                categorical_cols.append(col)

        ctype = (chart_type or "bar").strip().lower()
        chosen_x = x_col.strip() if x_col else ""
        chosen_y = y_col.strip() if y_col else ""

        if chosen_x and chosen_x not in headers:
            return {"success": False, "html_path": "", "error": f"Column '{chosen_x}' not found in CSV"}
        if chosen_y and chosen_y not in headers:
            return {"success": False, "html_path": "", "error": f"Column '{chosen_y}' not found in CSV"}

        if ctype == "histogram":
            target_col = chosen_y or chosen_x or (numeric_cols[0] if numeric_cols else "")
            if not target_col:
                return {"success": False, "html_path": "", "error": "No numeric column found for histogram"}
            vals = [self._to_float(r.get(target_col)) for r in rows]
            vals = [v for v in vals if v is not None]
            title = f"{os.path.basename(expanded)} — {target_col} Distribution"
            res = self.visualize_data({"values": vals, "label": target_col, "x_label": target_col}, "histogram", title)
            return {"success": res["success"], "html_path": res["html_path"]}

        if ctype == "scatter":
            if not chosen_x:
                chosen_x = numeric_cols[0] if numeric_cols else headers[0]
            if not chosen_y:
                others = [c for c in numeric_cols if c != chosen_x]
                chosen_y = others[0] if others else (numeric_cols[0] if numeric_cols else headers[-1])
            points = []
            for idx, r in enumerate(rows):
                xv = self._to_float(r.get(chosen_x))
                yv = self._to_float(r.get(chosen_y))
                if yv is not None:
                    points.append([xv if xv is not None else float(idx + 1), yv])
            title = f"{os.path.basename(expanded)} — {chosen_y} vs {chosen_x}"
            res = self.visualize_data(
                {"points": points, "label": f"{chosen_y} vs {chosen_x}", "x_label": chosen_x, "y_label": chosen_y},
                "scatter",
                title,
            )
            return {"success": res["success"], "html_path": res["html_path"]}

        # bar, line, pie
        if not chosen_x:
            chosen_x = categorical_cols[0] if categorical_cols else headers[0]
        if not chosen_y:
            others = [c for c in numeric_cols if c != chosen_x]
            chosen_y = others[0] if others else (numeric_cols[0] if numeric_cols else headers[-1])

        labels = []
        values = []
        for idx, r in enumerate(rows):
            yv = self._to_float(r.get(chosen_y))
            if yv is None:
                continue
            x_val = (r.get(chosen_x) or "").strip() or f"Row {idx + 1}"
            labels.append(x_val)
            values.append(yv)

        title = f"{os.path.basename(expanded)} — {chosen_y} by {chosen_x}"
        res = self.visualize_data(
            {"labels": labels, "values": values, "label": chosen_y, "x_label": chosen_x, "y_label": chosen_y},
            ctype,
            title,
        )
        return {"success": res["success"], "html_path": res["html_path"]}

    def comparison_chart(self, items: list, metrics: list, values: list) -> dict:
        """Create a grouped bar chart comparing items across metrics."""
        if not items or not metrics or not values:
            return {"success": False, "html_path": "", "chart_type": "bar", "error": "items, metrics, and values are required"}

        n_items = len(items)
        n_metrics = len(metrics)
        datasets = []

        # Shape 1 (item-major): len(values) == len(items), each row has len(metrics)
        if len(values) == n_items and all(isinstance(row, (list, tuple)) and len(row) == n_metrics for row in values):
            labels = [str(m) for m in metrics]
            for i_idx, item in enumerate(items):
                datasets.append({
                    "label": str(item),
                    "values": [self._to_float(v) or 0.0 for v in values[i_idx]],
                })
        # Shape 2 (metric-major): len(values) == len(metrics), each row has len(items)
        elif len(values) == n_metrics and all(isinstance(row, (list, tuple)) and len(row) == n_items for row in values):
            labels = [str(m) for m in metrics]
            for i_idx, item in enumerate(items):
                datasets.append({
                    "label": str(item),
                    "values": [self._to_float(values[m_idx][i_idx]) or 0.0 for m_idx in range(n_metrics)],
                })
        else:
            return {
                "success": False,
                "html_path": "",
                "chart_type": "bar",
                "error": "values shape must match [len(items)][len(metrics)] or [len(metrics)][len(items)]",
            }

        title = f"Comparison: {' vs '.join(str(it) for it in items[:4])}"
        if len(items) > 4:
            title += f" (+{len(items) - 4})"

        return self.visualize_data({"labels": labels, "datasets": datasets}, chart_type="bar", title=title)
