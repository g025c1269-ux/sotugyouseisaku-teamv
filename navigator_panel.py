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


class NavigatorPanel:
    def __init__(self, rect, ai_enabled=False, ai_model=None, ai_provider=None):
        self.rect = pygame.Rect(rect)
        self.detail = DetailedPanel(rect)
        self.font = self.detail._font(15)
        self.small = self.detail._font(13)
        self.tab_font = self.detail._font(12)
        self.heading = self.detail._font(20)
        self.selected = None
        self.open = False          # 観察モード開始時は元の情報パネルを表示 (「解説」ボタン/Nキーで開く)
        self.view = 'overview'
        self._before_genes = 'overview'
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
        self.annual = self.ai.controller.annual if self.ai is not None else AnnualHistory(ai_enabled=False)
        self._init_tab_layout()

    def _init_tab_layout(self):
        """共通タブバーの矩形を均等分割で構築する (通常=3タブ / AI=4タブ)。"""
        specs = (
            (('ai', 'AI解説'), ('overview', '観察メモ'), ('genes', '遺伝子の変化'), ('detail', '個体詳細'))
            if self.ai is not None else
            (('overview', '観察メモ'), ('genes', '遺伝子の変化'), ('detail', '個体詳細'))
        )
        bar_x = self.rect.x + 12
        bar_w = self.rect.width - 24
        tab_y, tab_h, gap = 46, 30, 6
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
                    if self.view in ('overview', 'ai'):
                        self._before_genes = self.view
                    self.open = True
                    self.view = 'genes'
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
                        if self.view in ('overview', 'ai'):
                            self._before_genes = self.view
                        self.view = 'genes'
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
        screen.blit(self.small.render('G:戻る / N:閉じる / Tab:個体詳細', True, (156, 183, 166)),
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
        screen.blit(self.small.render('N:閉じる / G:遺伝子 / Tab:個体詳細', True, (156, 183, 166)), (self.rect.x + 12, self.rect.bottom - 22))
