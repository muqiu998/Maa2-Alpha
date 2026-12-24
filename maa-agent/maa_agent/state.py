"""Pure interpretation of OCR evidence; absence of evidence stays unknown."""
import re


def parse_battle_hud(words):
    """Parse the fixed top-centre battle HUD (enemy counter and remaining life).

    The life counter is the single numeric OCR word after the blue life icon
    (x≈750 on the normalized 1280x720 capture). Enemy kills live further left.
    Both are read-only OCR evidence; low-confidence life reads are ignored.
    """
    result = {'kills': None, 'total': None, 'remaining_life': None, 'life_confidence': None}
    life_candidates = []
    for word in words:
        if not isinstance(word, dict):
            continue
        score = word.get('score', 0)
        text = str(word.get('text') or '').strip()
        box = word.get('box') or [0, 0, 0, 0]
        if score < .75 or not text:
            continue
        normalized = text.replace('O', '0')
        match = re.fullmatch(r'(\d+)\s*/\s*(\d+)', normalized)
        if match and 350 < box[0] < 750 and box[1] < 100:
            if result['kills'] is None:
                result.update(kills=int(match[1]), total=int(match[2]))
        life_text = normalized.translate(str.maketrans({'I': '1', 'l': '1', '|': '1'}))
        if re.fullmatch(r'\d{1,2}', life_text) and 700 <= box[0] <= 800 and box[1] < 90 and score >= .85:
            life_candidates.append((float(score), int(life_text)))
    if life_candidates:
        confidence, life = max(life_candidates, key=lambda item: item[0])
        result.update(remaining_life=life, life_confidence=confidence)
    return result


STAGE_MODES = ('normal', 'raid', 'hard')

# Fixed bottom controls of the stage-ready screen on the normalized 1280x720
# capture. These boxes are deliberately narrow: a stage title or prose that
# mentions a mode must never be mistaken for a selected mode.
_STAGE_START_ROI = (1000, 600, 280, 120)
_STAGE_SWITCH_ROI = (600, 610, 200, 110)


def _control_label(word, roi, minimum_score=.8):
    if not isinstance(word, dict):
        return None
    box = word.get('box')
    if not isinstance(box, (list, tuple)) or len(box) < 4:
        return None
    score = word.get('score', 0)
    if not isinstance(score, (int, float)) or score < minimum_score:
        return None
    try:
        x, y, width, height = (float(value) for value in box[:4])
    except (TypeError, ValueError):
        return None
    center_x, center_y = x + width / 2, y + height / 2
    rx, ry, rw, rh = roi
    if not (rx <= center_x <= rx + rw and ry <= center_y <= ry + rh):
        return None
    return re.sub(r'\s+', '', str(word.get('text') or ''))


def classify_stage_mode(words):
    """Read the selected battle mode from the stage-ready bottom controls.

    Real captured layouts:
      * raid selected:  right button "开始突袭", left switch "普通难度"
      * raid-capable stage in normal mode: right "开始行动", left "突袭模式"
      * plain normal stage: right "开始行动", no mode switch

    Absence or conflicting/weak OCR stays ``unknown``. Hard/adverse mode has
    no verified visual signature here and is never inferred by this function.
    """
    words = [word for word in (words or []) if isinstance(word, dict)]
    starts = {}
    switches = {}
    for word in words:
        for label in ('开始突袭', '开始行动'):
            if _control_label(word, _STAGE_START_ROI) == label:
                starts.setdefault(label, word)
        for label in ('普通难度', '突袭模式'):
            if _control_label(word, _STAGE_SWITCH_ROI) == label:
                switches.setdefault(label, word)

    start = next(iter(starts)) if len(starts) == 1 else None
    switch = next(iter(switches)) if len(switches) == 1 else None
    conflict = len(starts) > 1 or len(switches) > 1
    mode = 'unknown'
    raid_available = None
    if not conflict and start == '开始突袭' and switch in (None, '普通难度'):
        mode, raid_available = 'raid', True
    elif not conflict and start == '开始行动' and switch is None:
        mode, raid_available = 'normal', False
    elif not conflict and start == '开始行动' and switch == '突袭模式':
        mode, raid_available = 'normal', True
    start_word = starts.get(start)
    switch_word = switches.get(switch)
    return {
        'mode': mode,
        'start_label': start,
        'switch_label': switch,
        'raid_available': raid_available,
        'start_box': list(start_word['box'][:4]) if start_word else None,
        'switch_box': list(switch_word['box'][:4]) if switch_word else None,
        'conflict': conflict,
    }


def interpret(words, flags=None):
    flags = flags or {}
    words = [w for w in words if w.get('score', 0) >= .75 and w.get('text')]
    text = '\n'.join(w['text'] for w in words)
    compact = re.sub(r'\s', '', text)
    # Home themes can obscure individual labels. Corroborate recruitment with
    # multiple independent home cards in their normalized screen regions.
    def home_label(label, left, top, right, bottom):
        return any(label in w['text'] and left <= w['box'][0] < right
                   and top <= w['box'][1] < bottom for w in words)

    recruitment_entry = (home_label('干员寻访', 1000, 400, 1280, 570)
                         or (home_label('仓库', 1100, 530, 1280, 680)
                             and home_label('角色管理', 900, 300, 1280, 440)))
    themed_home = (home_label('公开招募', 900, 400, 1280, 570)
                   and recruitment_entry
                   and sum((home_label('编队', 650, 300, 940, 440),
                            home_label('干员', 900, 300, 1280, 440),
                            home_label('基建', 900, 530, 1180, 680))) >= 2)
    state = 'unknown'
    if '作战简报' in compact and '已歼灭' in compact:
        state = 'battle_report'
    elif '行动结束' in compact or 'MISSIONRESULTS' in compact.upper():
        # A retired/failed battle has a results screen that says both
        # “行动结束” and “理智返还”. It is still a settlement screen, not the
        # earlier “任务失败 / 点击画面以继续” modal. Treating it as failure made
        # exit_battle click the wrong close target and get stuck on results.
        state = 'settlement'
    elif ('行动失败' in compact or '任务失败' in compact or 'MISSIONFAILED' in compact.upper()
          or '理智返还' in compact):
        state = 'failure'
    elif flags.get('battle'):
        state = 'in_battle'
    elif flags.get('stars_3') or flags.get('stars_2'):
        state = 'settlement'
    elif all(t in compact for t in ['公开招募', '干员寻访', '仓库']) or themed_home:
        state = 'home'
    elif ('开始行动' in compact or '开始突袭' in compact) and ('敌方情报' in compact or '地图' in compact):
        state = 'stage_ready'
    elif '快捷编队' in compact and ('开始行动' in compact or '开始突袭' in compact):
        state = 'formation'
    elif '收起' in compact and '首页' in compact:
        state = 'quick_menu'
    elif '资源收集' in compact or '剿灭作战' in compact and '开始行动' not in compact:
        state = 'terminal'
    if state == 'unknown' and flags.get('menu'):
        state = 'navigable_page'

    def report_number(label):
        for word in words:
            if label not in word['text']:
                continue
            suffix = word['text'].split(label, 1)[1]
            digits = re.search(r'\d+', suffix)
            if digits:
                return int(digits[0])
            x, y, width, height = word['box']
            nearby = [w for w in words if re.fullmatch(r'\d+', w['text'])
                      and w['box'][0] >= x + width - 8
                      and abs(w['box'][1] + w['box'][3]/2 - y - height/2) < 25]
            if nearby:
                return int(min(nearby, key=lambda w: w['box'][0])['text'])
        return None

    results_failed = state == 'settlement' and (
        '理智返还' in compact or '任务失败' in compact or '行动失败' in compact
    )
    result = {'state': state, 'outcome': 'failed' if results_failed else 'unknown', 'kills': None, 'leaks': None,
              'stars': 3 if flags.get('stars_3') and not flags.get('stars_2') else 2 if flags.get('stars_2') and not flags.get('stars_3') else None,
              'remaining_life': None, 'auto_deploy_unlocked': True if '可以使用代理指挥了' in compact else None,
              'stage_text': [w['text'] for w in words if w['box'][0] > 750 and w['box'][1] < 180],
              'recognized_text': text}
    if state == 'battle_report':
        result.update(kills=report_number('已歼灭'), leaks=report_number('已攻入敌方数'), remaining_life=report_number('剩余防御点数'))
    elif state == 'failure':
        result['outcome'] = 'failed'
    elif state == 'in_battle':
        hud = parse_battle_hud(words)
        result.update(
            kills=hud['kills'],
            total=hud['total'],
            remaining_life=hud['remaining_life'],
            life_confidence=hud['life_confidence'],
        )
    return result


def verdict(observation, expected_kills=400):
    if observation['state'] == 'failure' or observation.get('outcome') == 'failed':
        return 'failed'
    if observation['state'] == 'settlement':
        if observation.get('stars') == 3:
            return 'full_clear'
        if observation.get('stars') == 2:
            return 'partial_clear'
    if observation['state'] != 'battle_report':
        return 'unknown'
    kills, leaks = observation['kills'], observation['leaks']
    if kills is None or leaks is None:
        return 'unknown'
    if kills == expected_kills and leaks == 0:
        return 'full_clear'
    return 'partial_clear'
