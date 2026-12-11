"""Assistant overview in the existing sidebar; detailed inspector stays available."""
import pygame

import config
import display_manager
from navigator_explainer import PROFILE_NAMES
from annual_report import AnnualHistory, waiting_population_reports
from status_panel import StatusPanel as DetailedPanel


# 遺伝子ビュー: 行=形質 / 列=種
GENE_TRAITS = (
    ('cold_resistance', '温度適性'),
    ('speed', '速度'),
    ('metabolism', '代謝'),
    ('river_tolerance', '川耐性'),
    ('mountain_tolerance', '山耐性'),
    ('immunity', '免疫'),
)
GENE_SPECIES = (
    ('herb', '草食たち', (171, 219, 143)),
    ('carn', '肉食組', (239, 190, 134)),
)
DEATH_CAUSE_SPECS = (
    ('starvation', '餓死', (240, 178, 86)),
    ('predation',  '捕食', (236, 108, 102)),
    ('disease',    '病死', (196, 126, 242)),
    ('age',        '寿命', (120, 196, 224)),
)
SPECIES_DEATH_CAUSES = {
    'herbivore': ('starvation', 'predation', 'disease', 'age'),
    'carnivore': ('starvation', 'disease', 'age'),
}


class NavigatorPanel:
    def __init__(self, rect, ai_enabled=False, ai_model=None, ai_provider=None):
        self.rect = pygame.Rect(rect)
        self.detail = DetailedPanel(rect)
        self.font = self.detail._font(15)
        self.small = self.detail._font(13)
        self.tab_font = self.detail._font(12)
        self.tiny = self.detail._font(11)
        self.heading = self.detail._font(20)
        self.selected = None
        self.open = False          # 観察モード開始時は元の情報パネルを表示 (「解説」ボタン/Nキーで開く)
        self.view = 'overview'
        self._before_genes = 'overview'
        self._before_deaths = 'overview'
        self.close_rect = pygame.Rect(self.rect.right - 65, 12, 53, 28)
        self.cards = waiting_population_reports()
        self.layouts = []
        self._annual_entry = None
        self.ai = None
        if ai_enabled:
            from ai_navigator import AINavigatorView
            self.ai = AINavigatorView(self.rect, model=ai_model, provider=ai_provider)
            self.view = 'ai'
            self._before_genes = 'ai'
            self._before_deaths = 'ai'
        self.annual = self.ai.controller.annual if self.ai is not None else AnnualHistory(ai_enabled=False)
        self._init_tab_layout()

    def _init_tab_layout(self):
        """共通タブバーの矩形を均等分割で構築する (通常=4タブ / AI=5タブ)。"""
        specs = (
            (('ai', 'AI解説'), ('overview', '観察'), ('genes', '遺伝子'), ('deaths', '死因'), ('detail', '詳細'))
            if self.ai is not None else
            (('overview', '観察メモ'), ('genes', '遺伝子'), ('deaths', '死因'), ('detail', '詳細'))
        )
        bar_x = self.rect.x + 12
        bar_w = self.rect.width - 24
        tab_y, tab_h = 46, 30
        gap = 4 if len(specs) >= 5 else 5
        n = len(specs)
        total_w = bar_w - gap * (n - 1)
        base_w, rem = divmod(total_w, n)
        rects = {}
        cur_x = bar_x
        self._tab_items = []
        for i, (key, label) in enumerate(specs):
            w = base_w + (1 if i >= n - rem else 0)
            r = pygame.Rect(cur_x, tab_y, w, tab_h)
            rects[key] = r
            self._tab_items.append((key, label, r))
            cur_x += w + gap
        self.ai_rect = rects.get('ai')
        self.overview_rect = rects['overview']
        self.genes_rect = rects['genes']
        self.deaths_rect = rects['deaths']
        self.detail_rect = rects['detail']

    def _sync_selection(self, org):
        if org is not None and not org.alive:
            org = None
        if org is not self.selected:
            self.selected = org
            if org is None and self.view == 'detail':
                self.view = 'overview'

    def handle_event(self, event, org, world=None):
        self._sync_selection(org)
        if world is not None and self.ai is not None:
            self.ai.controller.poll()
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_n:
                self.open = not self.open
                return True
            if event.key == pygame.K_g:
                if self.open and self.view == 'genes':
                    self.view = self._before_genes if (self._before_genes != 'ai' or self.ai is not None) else 'overview'
                else:
                    if self.view in ('overview', 'ai', 'deaths'):
                        self._before_genes = self.view
                    self.open = True
                    self.view = 'genes'
                return True
            if event.key == pygame.K_d:
                if self.open and self.view == 'deaths':
                    self.view = self._before_deaths if (self._before_deaths != 'ai' or self.ai is not None) else 'overview'
                else:
                    if self.view in ('overview', 'ai', 'genes'):
                        self._before_deaths = self.view
                    self.open = True
                    self.view = 'deaths'
                return True
            if event.key == pygame.K_TAB and self.selected is not None:
                self.open = True
                self.view = 'overview' if self.view == 'detail' else 'detail'
                self.detail.open = True
                return True
        if not self.open:
            return False
        if self.view == 'detail':
            consumed = self.detail.handle_event(event, self.selected)
            if not self.detail.open:
                self.view = 'overview'
            return consumed
        if event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            if self.rect.collidepoint(event.pos):
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if self.close_rect.collidepoint(event.pos):
                        self.open = False
                    elif self.ai is not None and self.ai_rect is not None and self.ai_rect.collidepoint(event.pos):
                        self.view = 'ai'
                    elif self.overview_rect.collidepoint(event.pos):
                        self.view = 'overview'
                    elif self.genes_rect.collidepoint(event.pos):
                        if self.view in ('overview', 'ai', 'deaths'):
                            self._before_genes = self.view
                        self.view = 'genes'
                    elif self.deaths_rect.collidepoint(event.pos):
                        if self.view in ('overview', 'ai', 'genes'):
                            self._before_deaths = self.view
                        self.view = 'deaths'
                    elif self.detail_rect.collidepoint(event.pos):
                        if self.selected is not None:
                            self.view = 'detail'
                            self.detail.open = True
                    elif self.view == 'ai':
                        self.ai.handle_event(event)
                return True
        if (self.view == 'ai' and event.type == pygame.MOUSEWHEEL
                and self.rect.collidepoint(display_manager.get_mouse_pos())):
            self.ai.handle_event(event)
        # A wheel over the navigator must never zoom the map behind it.
        return event.type == pygame.MOUSEWHEEL and self.rect.collidepoint(display_manager.get_mouse_pos())

    def _refresh(self, world, org):
        entry = self.annual.displayed()
        if entry is not self._annual_entry:
            self.cards = entry['population_reports'] if entry is not None else waiting_population_reports()
            self._annual_entry = entry

    def _wrap(self, text, font, width):
        lines, line = [], ''
        for char in text:
            if char == '\n':
                lines.append(line)
                line = ''
                continue
            if line and font.size(line + char)[0] > width:
                lines.append(line)
                line = char
            else:
                line += char
        if line:
            lines.append(line)
        return lines

    def _mascot(self, screen, center, color, radius=14):
        x, y = center
        pygame.draw.circle(screen, (15, 37, 29), (x, y + 1), radius + 2)
        pygame.draw.circle(screen, color, (x, y), radius)
        pygame.draw.ellipse(screen, (116, 187, 112), (x - 1, y - radius - 8, 12, 8))
        pygame.draw.line(screen, (63, 117, 70), (x, y - radius + 2), (x + 4, y - radius - 3), 2)
        for dx in (-5, 5):
            pygame.draw.circle(screen, (20, 48, 37), (x + dx, y - 2), 2)
        pygame.draw.arc(screen, (20, 48, 37), (x - 5, y + 1, 10, 7), 3.3, 6.1, 2)

    def _caption(self, report):
        if 'annual_caption' in report:
            return report['annual_caption']
        if not report['count']:
            return '観察対象なし'
        if report['profile'] == 'terrain':
            return f"平均 川{report['means']['river_tolerance']:.2f} / 山{report['means']['mountain_tolerance']:.2f}"
        if report['profile'] == 'balanced':
            return f"バランス型 {report['balanced_fraction']:.0%}"
        key = next((k for k,v in PROFILE_NAMES.items() if report['profile'].startswith(v + '_')), 'speed')
        label = {'river_tolerance':'川', 'mountain_tolerance':'山', 'speed':'速度', 'metabolism':'代謝', 'cold_resistance':'温度適性'}[key]
        if report['profile'] in ('mixed', 'varied'):
            return f"平均 速度{report['means']['speed']:.2f} / 川{report['means']['river_tolerance']:.2f}"
        level = 'LOW' if report['profile'].endswith('_low') else 'HIGH'
        fraction = report['distribution'][key][level] / report['count']
        return f"{label} {'低め' if level == 'LOW' else '高め'}{fraction:.0%} / 平均{report['means'][key]:.2f}"

    def _card(self, screen, y, height, title, caption, text, color):
        x, w = self.rect.x, self.rect.width
        screen.blit(self.font.render(title, True, color), (x + 12, y))
        cap = self.small.render(caption, True, (160, 187, 173))
        screen.blit(cap, (self.rect.right - 12 - cap.get_width(), y + 2))
        self._mascot(screen, (x + 25, y + 53), color)
        bubble = pygame.Rect(x + 47, y + 24, w - 59, height - 26)
        pygame.draw.polygon(screen, (29, 57, 44), [(bubble.left, y + 43), (bubble.left - 9, y + 50), (bubble.left, y + 57)])
        pygame.draw.rect(screen, (29, 57, 44), bubble, border_radius=10)
        pygame.draw.rect(screen, (53, 87, 66), bubble, 1, border_radius=10)
        font = self.font
        lines = self._wrap(text, font, bubble.width - 20)
        if len(lines) * (font.get_height() + 4) > bubble.height - 18:
            font = self.small
            lines = self._wrap(text, font, bubble.width - 20)
        line_height = font.get_height() + 4
        self.layouts.append((bubble, font, lines, line_height))
        for i, line in enumerate(lines):
            screen.blit(font.render(line, True, (231, 240, 226)), (bubble.x + 10, bubble.y + 9 + i * line_height))

    @staticmethod
    def _gene_change(gens, values):
        pairs = [(g, float(v)) for g, v in zip(gens, values) if v == v]
        if not pairs:
            return None, None
        cycle = max(1, int(getattr(config, 'SEASON_CYCLE', 12)))
        gen_now, last = pairs[-1]
        prev = next((v for g, v in reversed(pairs) if g <= gen_now - cycle), None)
        return last, (last - prev if prev is not None else None)

    def _draw_spark(self, screen, rect, gens, values, color):
        pygame.draw.rect(screen, (16, 36, 27), rect, border_radius=4)
        pygame.draw.rect(screen, (44, 76, 52), rect, 1, border_radius=4)
        mid = rect.bottom - 4 - int(0.5 * (rect.height - 8))
        pygame.draw.line(screen, (40, 70, 50), (rect.x + 2, mid), (rect.right - 2, mid), 1)
        n = len(gens)
        if n == 0:
            text = self.small.render('まだ記録なし', True, (120, 140, 128))
            screen.blit(text, text.get_rect(center=rect.center))
            return
        cycle = max(1, int(getattr(config, 'SEASON_CYCLE', 12)))

        def px(i):
            return rect.x + 2 + int((i / max(1, n - 1)) * (rect.width - 5))

        for i, g in enumerate(gens):
            if g % cycle == 0:
                x = px(i)
                pygame.draw.line(screen, (38, 64, 48), (x, rect.y + 2), (x, rect.bottom - 2), 1)
        points = [(px(i), rect.bottom - 4 - int(max(0.0, min(1.0, float(v))) * (rect.height - 8)))
                  for i, v in enumerate(values) if v == v]
        if len(points) >= 2:
            pygame.draw.lines(screen, color, False, points, 2)
            pygame.draw.circle(screen, (245, 248, 238), points[-1], 2)
        elif points:
            pygame.draw.circle(screen, color, points[0], 3)

    def _draw_header_and_tabs(self, screen, title, active_view):
        """全ビュー共通の1段目ヘッダー(アイコン+見出し+閉じる)と2段目タブバーを描画する。"""
        x = self.rect.x
        pygame.draw.rect(screen, (12, 29, 23), self.rect)
        self._mascot(screen, (x + 25, 25), (173, 209, 138), radius=13)
        screen.blit(self.heading.render(title, True, (232, 242, 220)), (x + 48, 13))

        mouse = display_manager.get_mouse_pos()
        close_hover = self.close_rect.collidepoint(mouse)
        pygame.draw.rect(screen, (65, 103, 66) if close_hover else (42, 72, 52), self.close_rect, border_radius=6)
        pygame.draw.rect(screen, (120, 165, 120) if close_hover else (64, 98, 74), self.close_rect, 1, border_radius=6)
        close_surf = self.small.render('閉じる', True, (235, 245, 226))
        screen.blit(close_surf, close_surf.get_rect(center=self.close_rect.center))

        tfont = self.tab_font if len(self._tab_items) >= 4 else self.small
        for key, label, rect in self._tab_items:
            enabled = key != 'detail' or self.selected is not None
            active = key == active_view
            hovered = enabled and (not active) and rect.collidepoint(mouse)
            if not enabled:
                fill, edge, ink = (17, 34, 27), (32, 52, 42), (86, 108, 96)
            elif active:
                fill, edge, ink = (62, 114, 72), (165, 214, 134), (246, 252, 240)
            elif hovered:
                fill, edge, ink = (38, 72, 54), (115, 165, 110), (235, 245, 230)
            else:
                fill, edge, ink = (24, 50, 38), (48, 80, 60), (185, 208, 192)
            pygame.draw.rect(screen, fill, rect, border_radius=6)
            pygame.draw.rect(screen, edge, rect, 2 if active else 1, border_radius=6)
            if active:
                pygame.draw.line(screen, (186, 232, 152), (rect.x + 8, rect.bottom - 2), (rect.right - 8, rect.bottom - 2), 2)
            txt = tfont.render(label, True, ink)
            screen.blit(txt, txt.get_rect(center=rect.center))

        pygame.draw.line(screen, (38, 66, 48), (x + 12, 82), (self.rect.right - 12, 82), 1)

    def _draw_genes(self, screen, world):
        x, w = self.rect.x, self.rect.width
        self._draw_header_and_tabs(screen, '遺伝子の変化', active_view='genes')
        screen.blit(self.small.render('世代ごとの平均 / 縦線=1年 / ▲▼=1年前との差', True, (155, 186, 165)),
                    (x + 12, 88))

        history = getattr(world, 'history', {}) or {}
        gens = history.get('generation') or []
        inner_x, inner_w = x + 12, w - 24
        gap = 10
        col_w = (inner_w - gap) // 2
        top, bottom = 128, self.rect.bottom - 30
        row_h = max(64, (bottom - top) // len(GENE_TRAITS))
        for j, (_, label, color) in enumerate(GENE_SPECIES):
            cx = inner_x + j * (col_w + gap)
            pygame.draw.circle(screen, color, (cx + 5, 115), 4)
            screen.blit(self.small.render(label, True, color), (cx + 14, 107))
        for i, (trait, name) in enumerate(GENE_TRAITS):
            for j, (prefix, _label, color) in enumerate(GENE_SPECIES):
                cx = inner_x + j * (col_w + gap)
                cy = top + i * row_h
                values = history.get(f'{prefix}_{trait}') or []
                last, delta = self._gene_change(gens, values)
                screen.blit(self.small.render(name if last is None else f'{name} {last:.2f}',
                                              True, (206, 224, 198)), (cx, cy))
                if delta is not None:
                    arrow = '▲' if delta > 0.005 else '▼' if delta < -0.005 else '→'
                    dcolor = ((150, 214, 150) if delta > 0.005
                              else (232, 150, 140) if delta < -0.005 else (150, 170, 158))
                    dt = self.small.render(f'{arrow}{abs(delta):.2f}', True, dcolor)
                    screen.blit(dt, (cx + col_w - dt.get_width(), cy))
                self._draw_spark(screen, pygame.Rect(cx, cy + 17, col_w, row_h - 23),
                                 gens, values, color)
        screen.blit(self.small.render('N:閉じる / G:遺伝子 / D:死因 / Tab:詳細', True, (156, 183, 166)),
                    (x + 12, self.rect.bottom - 22))

    def _draw_death_chart(self, screen, rect, gens, series_list):
        """世代ごとの死因推移を複数色の折れ線で描画する。"""
        pygame.draw.rect(screen, (15, 34, 26), rect, border_radius=5)
        pygame.draw.rect(screen, (44, 76, 52), rect, 1, border_radius=5)
        n = len(gens)
        if n == 0:
            txt = self.small.render('まだ記録なし', True, (120, 140, 128))
            screen.blit(txt, txt.get_rect(center=rect.center))
            return 0
        ymax = 0
        for _, vals in series_list:
            for v in vals[:n]:
                if v == v and v > ymax:
                    ymax = int(v)
        scale_max = max(1, ymax)
        mid_y = rect.bottom - 4 - int(0.5 * (rect.height - 8))
        pygame.draw.line(screen, (36, 62, 46), (rect.x + 2, mid_y), (rect.right - 2, mid_y), 1)
        cycle = max(1, int(getattr(config, 'SEASON_CYCLE', 12)))

        def px(i):
            return rect.x + 3 + int((i / max(1, n - 1)) * (rect.width - 7))

        for i, g in enumerate(gens):
            if g % cycle == 0:
                gx = px(i)
                pygame.draw.line(screen, (38, 64, 48), (gx, rect.y + 2), (gx, rect.bottom - 2), 1)

        for color, vals in series_list:
            pts = [
                (px(i), rect.bottom - 4 - int(max(0.0, min(1.0, float(v) / scale_max)) * (rect.height - 8)))
                for i, v in enumerate(vals[:n]) if v == v
            ]
            if len(pts) >= 2:
                pygame.draw.lines(screen, color, False, pts, 2)
                pygame.draw.circle(screen, color, pts[-1], 2)
            elif pts:
                pygame.draw.circle(screen, color, pts[0], 2)
        return ymax

    def _draw_deaths(self, screen, world):
        x, w = self.rect.x, self.rect.width
        self._draw_header_and_tabs(screen, '死因と感染状況', active_view='deaths')

        # 上部バー: 現在の感染者数
        status_rect = pygame.Rect(x + 12, 87, w - 24, 26)
        pygame.draw.rect(screen, (20, 44, 34), status_rect, border_radius=6)
        pygame.draw.rect(screen, (48, 82, 60), status_rect, 1, border_radius=6)
        if config.DISEASE_ENABLED:
            inf = world.count_infected() if hasattr(world, 'count_infected') else {'herbivore': 0, 'carnivore': 0}
            inf_h, inf_c = int(inf.get('herbivore', 0)), int(inf.get('carnivore', 0))
            inf_color = (224, 150, 250) if (inf_h + inf_c) > 0 else (182, 206, 190)
            status_txt = f'現在の感染者：草食 {inf_h}匹 / 肉食 {inf_c}匹'
        else:
            inf_color = (145, 168, 154)
            status_txt = '病気（感染症）：OFF'
        st_surf = self.small.render(status_txt, True, inf_color)
        screen.blit(st_surf, st_surf.get_rect(center=status_rect.center))

        # 死因4色の凡例行
        lx = x + 16
        for _cause, label, color in DEATH_CAUSE_SPECS:
            pygame.draw.rect(screen, color, (lx, 121, 10, 10), border_radius=2)
            ls = self.tab_font.render(label, True, (206, 224, 206))
            screen.blit(ls, (lx + 14, 118))
            lx += 14 + ls.get_width() + 18

        history = getattr(world, 'history', {}) or {}
        gens = history.get('generation') or []
        deaths_map = getattr(world, 'deaths', None) or {}
        cause_info = {c: (lbl, col) for c, lbl, col in DEATH_CAUSE_SPECS}

        species_rows = (
            ('herbivore', 'herb', '草食たち', (171, 219, 143), 138, 232),
            ('carnivore', 'carn', '肉食組',   (239, 190, 134), 378, 230),
        )
        for sp_key, prefix, sp_label, sp_color, sy, sh in species_rows:
            card = pygame.Rect(x + 12, sy, w - 24, sh)
            pygame.draw.rect(screen, (18, 40, 31), card, border_radius=8)
            pygame.draw.rect(screen, (44, 76, 54), card, 1, border_radius=8)

            sp_deaths = deaths_map.get(sp_key) or {}
            causes = SPECIES_DEATH_CAUSES[sp_key]
            totals = {c: int(sp_deaths.get(c, 0)) for c in causes}
            total_all = sum(totals.values())
            recents = {}
            for c in causes:
                arr = history.get(f'{prefix}_deaths_{c}') or []
                v = arr[-1] if arr and arr[-1] == arr[-1] else 0
                recents[c] = int(v)
            recent_all = sum(recents.values())

            # セクション見出し
            pygame.draw.circle(screen, sp_color, (card.x + 13, card.y + 15), 4)
            screen.blit(self.small.render(sp_label, True, sp_color), (card.x + 22, card.y + 7))
            tot_surf = self.tab_font.render(f'累計 {total_all}件 / 直近 {recent_all}件', True, (176, 200, 184))
            screen.blit(tot_surf, (card.right - 10 - tot_surf.get_width(), card.y + 8))

            # 死因内訳バー
            by = card.y + 29
            bar_x = card.x + 48
            bar_w = 148
            for c in causes:
                lbl, col = cause_info[c]
                cnt = totals[c]
                pct = int(round(100.0 * cnt / total_all)) if total_all > 0 else 0
                screen.blit(self.tab_font.render(lbl, True, col), (card.x + 10, by))
                bg_bar = pygame.Rect(bar_x, by + 3, bar_w, 9)
                pygame.draw.rect(screen, (28, 52, 40), bg_bar, border_radius=3)
                if total_all > 0 and cnt > 0:
                    fw = max(2, int(bar_w * (cnt / total_all)))
                    pygame.draw.rect(screen, col, (bar_x, by + 3, fw, 9), border_radius=3)
                num_txt = f'{cnt} ({pct}%) / +{recents[c]}'
                ns = self.tab_font.render(num_txt, True, (214, 228, 214))
                screen.blit(ns, (card.right - 10 - ns.get_width(), by))
                by += 20

            # 世代ごとの死因推移ミニグラフ
            chart_top = by + 16
            chart_h = max(54, card.bottom - 8 - chart_top)
            chart_rect = pygame.Rect(card.x + 10, chart_top, card.width - 20, chart_h)
            series = [(cause_info[c][1], history.get(f'{prefix}_deaths_{c}') or []) for c in causes]
            ymax = self._draw_death_chart(screen, chart_rect, gens, series)
            cap = f'世代ごとの推移 (縦線=1年 / 最大 {ymax}件)' if gens else '世代ごとの推移 (1世代ごとに更新)'
            screen.blit(self.tiny.render(cap, True, (150, 178, 160)), (card.x + 10, by + 2))

        screen.blit(self.small.render('N:閉じる / G:遺伝子 / D:死因 / Tab:詳細', True, (156, 183, 166)),
                    (x + 12, self.rect.bottom - 22))

    def advance(self, world, step_function, *args):
        if self.ai is None:
            return self.annual.advance(world, step_function, *args)
        return self.ai.controller.advance(world, step_function, *args)

    def close(self):
        if self.ai is not None:
            self.ai.controller.close()

    def draw(self, screen, org, world):
        if org is not None and (not org.alive or org not in world.organisms):
            org = None
        self._sync_selection(org)
        if self.ai is not None:
            self.ai.controller.poll()
        if not self.open:
            return
        if self.view == 'detail' and org is not None:
            self.detail.draw(screen, org, world)
            return
        self._refresh(world, org)
        if self.view == 'ai':
            self.ai.draw(screen, self)
            return
        if self.view == 'genes':
            self._draw_genes(screen, world)
            return
        if self.view == 'deaths':
            self._draw_deaths(screen, world)
            return
        self._draw_header_and_tabs(screen, 'リーフの観察メモ', active_view='overview')
        entry = self.annual.displayed()
        caption = (f"{entry['context']['year']}年目の総括" + ('（途中からの観察）' if entry['context']['partial'] else '')
                   if entry is not None else '最初の1年間を観察中！')
        screen.blit(self.small.render(caption, True, (155, 186, 165)), (self.rect.x + 12, 88))
        self.layouts = []
        cards_top = 112
        cards_gap = 10
        height = (self.rect.bottom - 30 - cards_top - cards_gap) // 2
        for i, (species, label, color) in enumerate((('herbivore','草食たち',(171, 219, 143)), ('carnivore','肉食組',(239, 190, 134)))):
            report = self.cards[species]
            title = f"{label} · {report['count']}匹" if report['count'] is not None else label
            self._card(screen, cards_top + i * (height + cards_gap), height,
                       title, self._caption(report), report['text'], color)
        screen.blit(self.small.render('N:閉じる / G:遺伝子 / D:死因 / Tab:詳細', True, (156, 183, 166)), (self.rect.x + 12, self.rect.bottom - 22))
