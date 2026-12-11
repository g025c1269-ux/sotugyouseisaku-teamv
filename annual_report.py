"""Read-only yearly snapshots using the game's existing seasonal calendar."""
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import uuid

import app_paths
import config
from navigator_explainer import NavigatorExplainer
from season_effects import season_of, year_of

DEATH_CAUSES = ('starvation', 'predation', 'disease', 'age')


def _world_deaths(world, species):
    raw = getattr(world, 'deaths', None)
    if isinstance(raw, dict) and isinstance(raw.get(species), dict):
        row = raw[species]
        return {c: int(row.get(c, 0)) for c in DEATH_CAUSES}
    return {c: 0 for c in DEATH_CAUSES}


def _world_infected_count(world, species):
    if hasattr(world, 'count_infected'):
        return int(world.count_infected().get(species, 0))
    return sum(
        1 for o in getattr(world, 'organisms', [])
        if o.alive and o.org_type == species and getattr(o, 'infected', False)
    )


def annual_fallback(context):
    parts = ['途中までの記録だよ。'] if context['partial'] else []
    for species, label in (('herbivore', '草食たち'), ('carnivore', '肉食組')):
        row = context['changes'][species]
        delta = row['count_delta']
        if row['end_count'] == 0:
            change = '観察の終わりには姿が見えなくなったね' if row['start_count'] else '年初も観察の終わりも姿が見えなかったね'
        else:
            change = '仲間が増えたね' if delta > 0 else '仲間が減ったね' if delta < 0 else '数を保っているね'
        parts.append(label + 'は' + change + '。')
    candidates = context['notable_trait_changes']
    if candidates:
        top = candidates[0]
        direction = '上がった' if top['delta'] > 0 else '下がった'
        parts.append(f"{top['species_label']}の平均{top['label']}が{direction}のも注目だよ。")
    elif any(t['delta'] is not None and t['active'] for row in context['changes'].values() for t in row['traits'].values()):
        parts.append('行動に使う平均形質には、大きな変化が目立たなかったよ。')
    else:
        parts.append('比べられる平均形質がないから、数の変化を見ておこう。')
    parts.append('次の観察でも、両方の群れと蓄えに注目しよう！')
    return ''.join(parts)


def annual_population_reports(context):
    """Freeze both overview cards from one completed year's observations."""
    reports = {}
    for species, label in (('herbivore', '草食たち'), ('carnivore', '肉食組')):
        row = context['changes'][species]
        delta = row['count_delta']
        start_label = '観察開始時' if context['partial'] else '年初'
        if row['end_count'] == 0:
            change = '年末には姿が見えなくなったね' if row['start_count'] else start_label + 'も年末も姿が見えなかったね'
        else:
            change = '仲間が増えたね' if delta > 0 else '仲間が減ったね' if delta < 0 else '数を保ったね'
        parts = [label + 'は' + change + '。']
        candidates = [(key, trait) for key, trait in row['traits'].items()
                      if trait['active'] and trait['delta'] is not None and abs(trait['delta']) >= .05]
        if candidates:
            _, trait = max(candidates, key=lambda item: (abs(item[1]['delta']), item[0]))
            direction = '上がった' if trait['delta'] > 0 else '下がった'
            parts.append(f"平均{trait['label']}が{direction}のも注目だよ。")
        elif any(t['active'] and t['delta'] is not None for t in row['traits'].values()):
            parts.append('平均の能力には、大きな変化が目立たなかったよ。')
        else:
            parts.append('平均の能力を比べる記録はそろっていないよ。')
        if species == 'herbivore':
            env = context['environment']
            if abs(env['temperature_delta']) >= .1:
                parts.append('気温は' + start_label + 'より' + ('高め' if env['temperature_delta'] > 0 else '低め') + 'で年末を迎えたよ。')
            elif env['observed_temperature_max'] - env['observed_temperature_min'] >= .1:
                parts.append('年内には気温の変化も見られたね。')
            elif env['food_count_delta']:
                parts.append('食べ物の数も' + start_label + 'より' + ('増えた' if env['food_count_delta'] > 0 else '減った') + 'ね。')
        else:
            parts.append('次の1年も、両方の群れを見守ろう！')
        snapshot = context['end']['species'][species]
        reports[species] = dict(copy.deepcopy(snapshot), text=''.join(parts),
                               annual_caption=f"{row['start_count']}→{row['end_count']}匹 ({delta:+d})")
    return reports


def waiting_population_reports():
    return {species: {'count': None, 'annual_caption': '年末に更新',
                      'text': '最初の1年間を観察中！年末に、' + label + 'の数と平均の能力の変化を振り返るよ。'}
            for species, label in (('herbivore', '草食たち'), ('carnivore', '肉食組'))}


class AnnualRecorder:
    def __init__(self):
        self.navigator = NavigatorExplainer()
        self.cycle = max(1, config.SEASON_CYCLE)
        self.starts = {}
        self.samples = {}
        self.records = {}
        self._generation = None
        self._last_step = -1

    def snapshot(self, world, generation):
        species = {}
        for key in ('herbivore', 'carnivore'):
            report = self.navigator.population(world.organisms, key, config.TEMPERATURE)
            entry = {k: copy.deepcopy(report[k]) for k in ('count', 'means', 'distribution', 'profile')}
            entry['deaths'] = _world_deaths(world, key)
            entry['infected_count'] = _world_infected_count(world, key)
            species[key] = entry
        return {
            'generation': int(generation), 'step': int(world.step_count),
            'temperature_c': float(config.TEMPERATURE),
            'food_count': int(world.food_grid.sum()), 'land_ratio': float(world.land_ratio),
            'species': species,
        }

    def before_step(self, world):
        generation = int(world.generation)
        self._generation = generation
        year = year_of(generation)
        if world.step_count < self._last_step:
            # Rewind only unfinished observations. Completed reports are first-visit history.
            for y in list(self.samples):
                if y not in self.records:
                    self.samples[y] = {g: s for g, s in self.samples[y].items() if s['step'] <= world.step_count}
                    if y > year or self.starts[y]['step'] > world.step_count:
                        self.starts.pop(y, None)
                        self.samples.pop(y, None)
        self._last_step = world.step_count
        if year in self.records:
            return
        if year not in self.starts:
            self.starts[year] = self.snapshot(world, generation)
        prev_sample = self.samples.setdefault(year, {}).get(generation)
        cur_inf = {sp: _world_infected_count(world, sp) for sp in ('herbivore', 'carnivore')}
        if prev_sample is not None and isinstance(prev_sample.get('infected'), dict):
            peak_inf = {sp: max(int(prev_sample['infected'].get(sp, 0)), cur_inf[sp]) for sp in ('herbivore', 'carnivore')}
        else:
            peak_inf = cur_inf
        sample = {'generation': generation, 'step': int(world.step_count),
                  'temperature_c': float(config.TEMPERATURE), 'season': season_of(generation),
                  'food_spawn_multiplier': float(config.SEASON_FOOD_MULT[season_of(generation)]),
                  'infected': peak_inf}
        self.samples[year][generation] = sample

    def after_step(self, world, generation_finished, done, extinct):
        generation = self._generation
        year = year_of(generation)
        if year in self.records:
            return None
        boundary = (generation_finished and generation % self.cycle == 0
                    and (not extinct or world.step_count % config.MAX_STEPS_PER_GEN == 0))
        if not boundary and not done:
            return None
        start = self.starts[year]
        end = self.snapshot(world, generation)
        observations = list(self.samples[year].values())
        changes, notable = {}, []
        labels = {s['key']: s['label'] for s in self.navigator.classifier.stats}
        mode = self.navigator.classifier.current_mode()
        inactive = {s['key'] for s in self.navigator.classifier.stats if mode in s.get('inactive_in', [])}
        for key, label in (('herbivore', '草食'), ('carnivore', '肉食')):
            a, b = start['species'][key], end['species'][key]
            traits = {}
            for trait in sorted(a['means'].keys() | b['means'].keys()):
                first, last = a['means'].get(trait), b['means'].get(trait)
                delta = last - first if first is not None and last is not None else None
                traits[trait] = {'label': labels[trait], 'start': first, 'end': last, 'delta': delta,
                                 'active': trait not in inactive,
                                 'end_level': self.navigator.classifier.classify(trait, last) if last is not None else None}
                if delta is not None and abs(delta) >= .05 and trait not in inactive:
                    notable.append({'species_label': label, 'label': labels[trait], 'delta': delta})
            start_d = a.get('deaths') or {c: 0 for c in DEATH_CAUSES}
            end_d = b.get('deaths') or {c: 0 for c in DEATH_CAUSES}
            annual_deaths = {c: max(0, int(end_d.get(c, 0)) - int(start_d.get(c, 0))) for c in DEATH_CAUSES}
            annual_deaths['total'] = sum(annual_deaths.values())
            end_inf = int(b.get('infected_count', 0))
            obs_infs = [int((s.get('infected') or {}).get(key, 0)) for s in observations]
            peak_inf = max(obs_infs + [int(a.get('infected_count', 0)), end_inf])
            changes[key] = {'start_count': a['count'], 'end_count': b['count'],
                            'count_delta': b['count'] - a['count'],
                            'count_change_fraction': (b['count'] - a['count']) / a['count'] if a['count'] else None,
                            'deaths': annual_deaths, 'peak_infected': peak_inf, 'end_infected': end_inf,
                            'traits': traits, 'end_distribution': b['distribution'], 'end_profile': b['profile']}
        notable.sort(key=lambda r: (-abs(r['delta']), r['species_label'], r['label']))
        partial = (not boundary or start['generation'] != (year - 1) * self.cycle + 1
                   or start['step'] % config.MAX_STEPS_PER_GEN != 0)
        temperatures = [s['temperature_c'] for s in observations] + [end['temperature_c']]
        context = {
            'target': 'annual', 'year': year, 'generations_per_year': self.cycle,
            'partial': partial, 'year_completed': bool(boundary), 'reason': 'extinction' if extinct else 'year_end' if boundary else 'simulation_end',
            'action_mode': mode, 'start': start, 'end': end, 'snapshot': {'generation': generation, 'step': end['step']},
            'changes': changes, 'notable_trait_changes': notable,
            'environment': {'temperature_start': start['temperature_c'], 'temperature_end': end['temperature_c'],
                            'temperature_delta': end['temperature_c'] - start['temperature_c'],
                            'observed_temperature_min': min(temperatures), 'observed_temperature_max': max(temperatures),
                            'generation_observations': observations,
                            'food_count_delta': end['food_count'] - start['food_count'],
                            'events': None, 'event_note': '災害・環境イベントの履歴取得機能はない。演出を災害と解釈しない。'},
            'interpretation': '平均の変化は遺伝の因果証明ではない。絶滅後の平均はnull。温度適性は高いほど寒さに強いという意味ではない。代謝は容量と基本消費の両方を増す。速度は2マス移動の確率、川と山の適応は該当地形での移動消費を減らす。環境と増減の因果は未検証。',
        }
        self.records[year] = copy.deepcopy(context)
        return context


class AnnualHistory:
    def __init__(self, log_path=None, ai_enabled=True):
        self.ai_enabled = ai_enabled
        self.recorder = AnnualRecorder()
        self.entries = {}
        self.selected_year = None  # None follows the latest completed response.
        self.log_path = Path(log_path) if log_path is not None else app_paths.reports_dir() / (
            datetime.now(timezone.utc).strftime('annual_%Y%m%dT%H%M%S_') + uuid.uuid4().hex[:8] + '.json')
        self.save_error = ''

    def add(self, context):
        year = context['year']
        if year in self.entries:
            return False
        completed = context['year_completed']
        self.entries[year] = {'context': copy.deepcopy(context), 'fallback': annual_fallback(context) if completed else '',
                              'status': ('queued' if self.ai_enabled else 'fallback') if completed else 'incomplete',
                              'population_reports': annual_population_reports(context) if completed else None,
                              'text': '', 'error': '', 'raw_response': None, 'request': None}
        self.save()
        return True

    def advance(self, world, step_function, step_in_gen, extinct, done):
        """Observe every real step; publish only at a completed calendar boundary."""
        if done:
            return step_in_gen, extinct, done
        self.recorder.before_step(world)
        result = step_function(world, step_in_gen, extinct, done)
        context = self.recorder.after_step(world, result[0] == 0, result[2], result[1])
        if context is not None:
            self.add(context)
        return result

    @property
    def markdown_path(self):
        # 単一ファイルへ毎回上書きする (実行のたびにファイルが増えないように)
        return self.log_path.parent / 'annual_summary.md'

    @staticmethod
    def _source_label(entry, partial):
        if entry.get('text'):
            label = 'AI総括'
        else:
            label = {'interrupted': '未完了（通常解説）', 'incomplete': '途中（未完成）',
                     'fallback': '通常解説（AI生成失敗）'}.get(entry.get('status'), '生成待ち')
        return label + '・途中まで' if partial else label

    @staticmethod
    def _sentence_breaks(text):
        # 句点・感嘆・疑問の直後で改行し、Markdownでも文ごとに読みやすくする
        parts = re.split(r'(?<=[。！？!?])(?![。！？!?])', text)
        return '\n'.join(part for part in parts if part)

    def markdown(self):
        lines = ['# 生態系シミュレーション 年間総括', '',
                 f'- 1年 = {self.recorder.cycle}世代']
        years = sorted(self.entries)
        if years:
            lines.append(f'- 記録した年: {years[0]}〜{years[-1]}年目')
        lines.append('')
        for year in years:
            entry = self.entries[year]
            context = entry['context']
            changes, env = context['changes'], context['environment']
            lines.append(f"## {year}年目（第{context['start']['generation']}〜{context['end']['generation']}世代）"
                         f" — {self._source_label(entry, context.get('partial'))}")
            lines.append('')
            summary = [f"{label} {changes[key]['start_count']}→{changes[key]['end_count']}匹"
                       f"（{changes[key]['count_delta']:+d}）"
                       for key, label in (('herbivore', '草食'), ('carnivore', '肉食'))]
            start_c, end_c = env.get('temperature_start'), env.get('temperature_end')
            if start_c is not None and end_c is not None:
                summary.append(f'気温 {start_c:.1f}→{end_c:.1f}°C')
            lines += [' / '.join(summary), '']
            body = self._sentence_breaks(entry.get('text') or entry.get('fallback') or '（本文なし）')
            if entry.get('error'):
                lines += [body, '', f"- エラー: {entry['error']}"]
            else:
                lines.append(body)
            lines.append('')
        return '\n'.join(lines).rstrip() + '\n'

    def save(self):
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.log_path.with_suffix('.tmp')
            temp.write_text(json.dumps({'calendar': {'generations_per_year': self.recorder.cycle},
                                        'reports': list(self.entries.values())}, ensure_ascii=False, allow_nan=False, indent=2), encoding='utf-8')
            temp.replace(self.log_path)
            self.save_error = ''
        except (OSError, ValueError):
            self.save_error = 'レポートを保存できないよ。画面の履歴は引き続き使えるよ。'
            return
        try:
            temp = self.markdown_path.with_suffix('.tmp')
            temp.write_text(self.markdown(), encoding='utf-8')
            temp.replace(self.markdown_path)
        except (OSError, ValueError):
            self.save_error = 'Markdownを保存できないよ。レポート(JSON)は保存できたよ。'

    def displayed(self):
        if self.selected_year is not None:
            return self.entries.get(self.selected_year)
        ready = [y for y, r in self.entries.items() if r['status'] in ('ready', 'fallback', 'interrupted')]
        return self.entries[max(ready)] if ready else None

    def navigate(self, direction):
        years = sorted(y for y, r in self.entries.items() if r['status'] in ('ready', 'fallback', 'interrupted'))
        if not years:
            return
        current = self.selected_year if self.selected_year in years else years[-1]
        self.selected_year = years[max(0, min(len(years) - 1, years.index(current) + direction))]
